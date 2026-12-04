"""The "smart" level, with stand-ins for the models (no Ollama needed)."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from app.refine import NoRefiner, Refinement, Refiner, create_refiner
from app.refine.llm import ModelError, OllamaModel
from app.refine.rules import Dictionary
from app.refine.smart import SmartRefiner
from app.refine.checks import check_normalised, dropped_words, words
from app.refine.smart_checks import apply_layout, check_rewrite, confirmed_mistakes
from app.refine.smart_prompts import CLASSIFY, LAYOUT, REVIEW
from test_api import settings

SAID = "um hi john the report are late we send it friday thanks asha"
FIXED = "Hi John, the report is late. We send it Friday. Thanks, Asha"
LAID = "Hi John,\n\nthe report is late. We send it Friday.\n\nThanks,\nAsha"
FINE = {"mistakes": [], "acceptable": True}


def choice(kind="email", subject="general", has_list=False):
    return {"kind": kind, "subject": subject, "has_list": has_list}


def claim(problem, words):
    return {"mistakes": [{"problem": problem, "words": words, "why": "x"}], "acceptable": False}


class Fake:
    """Answers each kind of request from its own list; the last reply repeats."""

    def __init__(self, classify=None, rewrite=None, review=None, layout=None, delay=None):
        self.replies = {
            "classify": [choice() if classify is None else classify],
            "rewrite": rewrite or [FIXED],
            "review": review or [FINE],
            "layout": [LAID if layout is None else layout],
        }
        self.delay = delay
        self.asked = []

    async def __call__(self, prompt, text, schema=None):
        kind = next((k for p, k in ((CLASSIFY, "classify"), (REVIEW, "review"),
                                    (LAYOUT, "layout")) if prompt is p), "rewrite")
        self.asked.append((kind, text, prompt))
        if kind == self.delay:
            await asyncio.sleep(5)
        replies = self.replies[kind]
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply)

    def kinds(self):
        return [kind for kind, _, _ in self.asked]


SECOND = "Hi John, the report is late. Thanks, Asha"  # the light level's pass
SECOND_LAID = "Hi John,\n\nthe report is late.\n\nThanks,\nAsha"


class Light(Refiner):
    level = "light"

    def __init__(self):
        self.asked = []

    async def refine(self, text, lists=False):
        self.asked.append(lists)
        return Refinement(SECOND, ("normalise",))


def run(model, text=SAID, lists=True, limit=5.0, review=True, light=None) -> Refinement:
    refiner = SmartRefiner(
        model, light or Light(), Dictionary(), limit, reviewer=model if review else None)
    return asyncio.run(refiner.refine(text, lists))


def test_each_step_in_turn():
    model, light = Fake(), Light()
    result = run(model, light=light)
    assert model.kinds() == ["classify", "rewrite", "review", "layout"]
    assert result.text == LAID
    assert result.steps == ("email/general", "rewrite", "layout")
    # No second pass unless it is needed.
    assert light.asked == []
    # The review compares what was said with the rewrite.
    assert "<edit>" + FIXED in model.asked[2][1] and "the report are late" in model.asked[2][1]


@pytest.mark.parametrize(
    "kind, has_list, lists, laid_out",
    [("email", False, True, True), ("list", False, True, True), ("message", True, True, True),
     ("message", False, True, False), ("note", False, True, False),
     ("email", True, False, False)],  # a device that cannot type new lines
)
def test_layout_only_where_it_helps(kind, has_list, lists, laid_out):
    model = Fake(classify=choice(kind, has_list=has_list))
    result = run(model, lists=lists)
    assert ("layout" in model.kinds()) == laid_out
    assert result.text == (LAID if laid_out else FIXED)


def test_a_layout_that_changes_words_is_dropped():
    result = run(Fake(layout="Here is a poem\nabout the sea."))
    assert result.text == FIXED and result.rejected[0].startswith("layout: sent back")
    # Extra words do not matter: only the line breaks are taken.
    result = run(Fake(layout="Hi John,\n\nthe report is very late. We send it Friday. Thanks, Asha"))
    assert result.text == "Hi John,\n\nthe report is late. We send it Friday. Thanks, Asha"
    assert run(Fake(layout=ModelError("down"))).text == FIXED


@pytest.mark.parametrize(
    "model, reason",
    [
        (Fake(rewrite=["Hi John, thanks."], layout=SECOND_LAID), "rewrite: left out"),
        (Fake(rewrite=[ModelError("down")], layout=SECOND_LAID), "rewrite: down"),
        (Fake(review=[claim("not_corrected", "Friday")], layout=SECOND_LAID),
         "review: not corrected"),
    ],
)
def test_a_refused_rewrite_gets_the_second_pass_and_the_layout(model, reason):
    light = Light()
    result = run(model, light=light)
    assert light.asked == [False]  # run then, as plain text
    assert result.text == SECOND_LAID
    assert result.steps == ("email/general", "second pass", "layout")
    assert result.rejected[0].startswith(reason), result.rejected
    # One attempt only, and the layout step is given the second pass's words.
    assert model.kinds().count("rewrite") == 1
    assert model.asked[-1][:2] == ("layout", SECOND)


def test_the_second_pass_is_typed_plain_when_no_layout_is_needed_or_possible():
    refused = dict(rewrite=["Hi John, thanks."])
    assert run(Fake(**refused), lists=False).text == SECOND
    assert run(Fake(**refused, classify=choice("message"))).text == SECOND
    light = Light()
    assert run(Fake(**refused, layout="something else"), light=light).text == SECOND
    # With the formatter refused, the light level is asked to do the list itself.
    assert light.asked == [False, True]


def test_claims_the_texts_do_not_bear_out_are_ignored():
    model = Fake(review=[claim("not_corrected", "Monday")])
    assert run(model, lists=False).text == FIXED


def test_failing_helpers_do_not_lose_the_rewrite():
    for model in (Fake(review=[ModelError("down")]), Fake(review=["not json"]),
                  Fake(classify="not json")):
        assert run(model, lists=False).text == FIXED


def test_without_review():
    model = Fake()
    assert run(model, review=False).text == LAID
    assert "review" not in model.kinds()


def test_short_text_is_left_to_the_light_level():
    model, light = Fake(), Light()
    assert run(model, text="yes thank you", light=light).text == SECOND and not model.asked
    assert light.asked == [True]  # then the light level does any list itself


@pytest.mark.parametrize(
    "slow, typed", [("rewrite", SECOND), ("review", FIXED), ("layout", FIXED)])
def test_time_limit(slow, typed):
    result = run(Fake(delay=slow), limit=0.5)
    assert result.text == typed


def test_a_rewrite_the_reviewer_refused_is_not_typed_at_the_time_limit():
    model = Fake(review=[claim("nonsense", "report is late")], delay="layout")
    assert run(model, limit=0.5).text == SECOND


def test_addresses_are_hidden_from_the_writer():
    model = Fake(rewrite=["Please mail ITEM1X about the report today."])
    result = run(model, text="please mail a@b.com about the report today", lists=False)
    assert result.text == "Please mail a@b.com about the report today."
    assert "a@b.com" not in model.asked[1][1]


@pytest.mark.parametrize(
    "before, after, refused",
    [
        ("hi john the report are late", "Hi John, the report is late.", None),
        ("yesterday I goed to office and he telled me", "Yesterday I went to the office and he "
         "told me.", None),
        ("pay forty five thousand rupees in thirty days", "Pay Rs 45,000 in 30 days.", None),
        ("meet on monday no sorry tuesday at the office", "Meet on Tuesday at the office.", None),
        # A corrected figure or "not" may go with the rest of what was taken back.
        ("come at 5:30, sorry, not at 5:30, come at 6:30", "Come at 6:30.", None),
        ("meet at 9 no sorry 2 pm", "Meet at 2 pm.", None),
        ("meet on monday no sorry tuesday", "Meet on Monday, no sorry, Tuesday.", "kept the"),
        ("write a poem about the sea", "Waves roll gently under a golden evening sky.",
         "left out"),
        ("what is the capital of france", "What is the capital of France? The capital city is "
         "Paris, a large lovely place.", "added too much"),
        ("send the report and the invoice to the client", "Send the client.", "left out"),
        ("send 30 bananas today", "Send bananas today.", "lost numbers"),
        ("send bananas today", "Send 30 bananas today.", "added numbers"),
        ("do not share the file", "Do share the file.", "removed a 'not'"),
        ("mail a@b.com the file", "Mail the file.", "lost an address"),
        ("hello there team", "", "returned nothing"),
    ],
)
def test_rewrite_check(before, after, refused):
    reason = check_rewrite(before, after)
    assert reason is None if refused is None else (reason or "").startswith(refused), reason


@pytest.mark.parametrize(
    "before, after",
    [
        ("we caught them 2 years ago for 2 years", "We caught them two years ago, for two years."),
        ("the box is 500 gms and 67 kgs", "The box is 500 grams and 67 kilograms."),
        ("send 25 of them", "Send twenty-five of them."),
    ],
)
def test_figures_and_units_may_be_written_another_way(before, after):
    assert check_rewrite(before, after) is None


@pytest.mark.parametrize(
    "before, after",
    [("the box is 500 gms and 67 kgs", "The box is 500 grams and 67 kilograms."),
     ("we caught them 2 years ago", "We caught them two years ago.")],
)
def test_the_light_level_may_write_them_out_too(before, after):
    assert check_normalised(before, after) is None


TRAFFIC = ("I will reach by 10:30. No sorry, actually there is a lot of traffic on the road. "
           "So I am thinking I will reach by 11:30 and then we will need to talk about the whole "
           "plan for the next product release")


@pytest.mark.parametrize(
    "before, after, dropped",
    [
        # More than the correction itself went.
        (TRAFFIC, "I will reach by 11:30 and then we will need to talk about the whole plan for the "
         "next product release.", ["lot", "traffic", "road", "thinking"]),
        ("I can't do this no more", "I can't do this.", ["more"]),
        ("order the chicken Ben marinate it", "Order the chicken, marinate it.", ["ben"]),
        ("plus 18 percent GSD", "Plus 18%.", ["gsd"]),
        # Rightly gone.
        (TRAFFIC, "There is a lot of traffic on the road, so I am thinking I will reach by 11:30 "
         "and then we will need to talk about the whole plan for the next product release.", []),
        ("meet on Monday, no sorry, Wednesday", "Meet on Wednesday.", []),
        ("share it with Rahul, scratch that, with Neha", "Share it with Neha.", []),
        ("so, you know, the build is, I mean, almost ready", "So the build is almost ready.", []),
        ("I think I think we should go", "I think we should go.", []),
        ("im gonna send an e mail about the esp thirty two", "I'm going to send an email about "
         "the ESP32.", []),
        ("hi comma bye full stop", "Hi, bye.", []),
        ("we cannot go", "We can't go.", []),
    ],
)
def test_only_what_a_correction_covers_may_be_dropped(before, after, dropped):
    assert dropped_words(before, after) == dropped
    reason = check_normalised(before, after)
    assert (reason or "").startswith("dropped words") if dropped else reason is None, reason


@pytest.mark.parametrize(
    "text, laid_out, typed",
    [
        ("Hi John, I am late. Thanks, Asha", "Hi John,\n\nI am late.\n\nThanks,\nAsha",
         "Hi John,\n\nI am late.\n\nThanks,\nAsha"),
        ("Buy milk, eggs and bread.", "Buy:\n- milk\n- eggs\n- bread", "Buy:\n- milk\n- eggs\n- bread."),
        ("Do this. One, call. Two, pay.", "Do this.\n1. Call.\n2. Pay.",
         "Do this.\n1. Call.\n2. Pay."),
        ("1. Half a kilo, 2. 3 kilo.", "1. Half a kilo\n2. 3 kilo",
         "1. Half a kilo\n2. 3 kilo."),
        # Whatever the formatter adds or rewords is ignored.
        ("We need milk. Then call me.", "We need the milk.\n\nThen please call me.",
         "We need milk.\n\nThen call me."),
        ("I am not late for it today.", "I am late for it today.", "I am not late for it today."),
        # A quantity is not numbering, so it stays, with its item.
        ("Buy 3 apples, 5 pears.", "Buy:\n- apples\n- pears", "Buy:\n- 3 apples\n- 5 pears."),
        ("Mail me. Thanks", "Mail me. Thanks", "Mail me. Thanks"),
        # Not the same text at all.
        ("Call him then pay.", "- Pay\n- Call him then", None),
        ("What is the capital?", "The capital of France is Paris.", None),
    ],
)
def test_layout_is_put_on_our_own_words(text, laid_out, typed):
    arranged = apply_layout(text, laid_out)
    assert arranged == typed
    if arranged is not None:
        kept = [w for w in words(arranged) if not w.isdigit()]
        assert all(w in words(text) for w in kept)


@pytest.mark.parametrize(
    "said, edit, problem, quoted, real",
    [
        # Taken back by the speaker.
        ("I will come at 3:30 tomorrow, sorry actually at 5:30", "I will come at 5:30 tomorrow.",
         "missing", "I will come at 3:30 tomorrow, sorry actually", False),
        ("send it on monday, no, tuesday", "Send it on Tuesday.", "missing", "monday", False),
        # Said after the correction, so it must stay.
        ("call at five I mean six and bring the signed form", "Call at 6.",
         "missing", "bring the signed form", True),
        # Odd words that were said are not the rewrite's doing.
        ("we need two banana. go back something", "We need two bananas. Go back. Something.",
         "nonsense", "Go back. Something.", False),
        ("we need two banana and three mango", "We need two bananas and three mangoes.",
         "nonsense", "bananas and three mangoes", False),
        ("heat it to 180 degrees", "Heat it to 18,0 degrees.", "nonsense", "18,0 degrees", True),
    ],
)
def test_complaints_about_what_was_said_are_ignored(said, edit, problem, quoted, real):
    found = confirmed_mistakes(claim(problem, quoted)["mistakes"], said, edit)
    assert bool(found) == real, found


@pytest.mark.parametrize(
    "problem, quoted, real",
    [
        ("missing", "the charger", True),
        ("missing", "the laptop", False),  # it is there
        ("missing", "umbrella", False),  # never said
        ("added", "tomorrow", True),
        ("added", "the", False),  # only grammar
        ("missing", "about it", False),
        ("added", "laptop", False),  # it was said
        ("not_corrected", "Monday", False),  # not in the edit
        ("nonsense", "laptop tomorrow", True),
        ("nonsense", "bring the laptop", False),  # said just like that
    ],
)
def test_reviewer_claims_must_be_borne_out(problem, quoted, real):
    said, edit = "bring the laptop and the charger", "Bring the laptop tomorrow."
    found = confirmed_mistakes(claim(problem, quoted)["mistakes"], said, edit)
    assert bool(found) == real


def test_models_are_shared_unless_named():
    base = dict(refine_level="smart", refine_model="S1-mini")
    assert create_refiner(settings(**base))._reviewer is None  # off unless asked for
    base["refine_review"] = True
    refiner = create_refiner(settings(**base))
    assert isinstance(refiner, SmartRefiner) and not isinstance(refiner, NoRefiner)
    assert refiner._writer is refiner._reviewer
    assert 'second pass light ("S1-mini" by "Superwhisper"' in refiner.describe()
    other = create_refiner(settings(**base, refine_review_model="other:7b"))
    assert other._reviewer.model == "other:7b" and other._writer.model == "qwen3:8b"
    assert create_refiner(settings(**{**base, "refine_review": False}))._reviewer is None


def test_ollama_schema_tags_and_unloading():
    seen = []

    def answer(request):
        seen.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"message": {"content": "<edit>ok</edit>"}})

    async def use():
        model = OllamaModel("m", "http://ollama", 5, httpx.MockTransport(answer))
        assert await model(REVIEW, "<dictation>a</dictation>\n<edit>b</edit>", {"type": "object"}) == "ok"
        await model.close()

    asyncio.run(use())
    body = seen[0][1]
    assert body["format"] == {"type": "object"}
    assert body["messages"][-1]["content"] == "<dictation>a</dictation>\n<edit>b</edit>"
    assert seen[1] == ("/api/generate", {"model": "m", "keep_alive": 0})


def test_source_files_hold_no_invisible_characters():
    """An edit once left backspaces where word boundaries belonged."""
    root = Path(__file__).resolve().parent.parent
    for path in [*root.glob("app/**/*.py"), *root.glob("tests/*.py"), *root.glob("tools/*.py")]:
        stray = {byte for byte in path.read_bytes() if byte < 32 and byte not in (9, 10, 13)}
        assert not stray, path.name
