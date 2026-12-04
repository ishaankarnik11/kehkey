"""The refiner, with a stand-in for the model (no Ollama needed)."""

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.refine import NoRefiner, Refinement, Refiner, create_refiner
from app.refine.choices import create_refiners
from app.refine.checks import check_corrections, check_normalised, check_punctuation
from app.refine.light import LightRefiner, S1Refiner
from app.refine.llm import ModelError, OllamaModel
from app.refine.numbers import invented_numbers, lost_units
from app.refine.prompts import CORRECTIONS, PUNCTUATION
from app.refine.rules import Dictionary, addresses, protect, remove_fillers, restore
from app.refine.s1mini import PIECE_CHARS, SYSTEM_PROMPT, S1Mini, pieces
from app.textclean import clean_for_typing
from test_api import AUTH, STREAM, FakeProvider, TalkativeProvider, settings


@pytest.mark.parametrize(
    "said, typed",
    [
        ("alexattherategmaildotcom", "alex@gmail.com"),
        ("Mail Alex at the rate gmail dot com.", "Mail alex@gmail.com."),
        ("priya dot sharma at the rate example dot co dot in", "priya.sharma@example.co.in"),
        ("to Sam @ example.org today", "to sam@example.org today"),
        ("see www dot example dot com now", "see www.example.com now"),
        # As speech-to-text has written it.
        ("report to Alex at therategmail.com by five", "report to alex@gmail.com by five"),
        ("mail alex attherate gmail dot com", "mail alex@gmail.com"),
        # Left alone.
        ("I bought it at the rate of fifty rupees.", "I bought it at the rate of fifty rupees."),
        ("Send it to alex@gmail.com. In an hour.", "Send it to alex@gmail.com. In an hour."),
        ("the dot com boom, at the rate we go", "the dot com boom, at the rate we go"),
    ],
)
def test_addresses(said, typed):
    assert addresses(said) == typed


@pytest.mark.parametrize(
    "said, typed",
    [
        ("Um, send it, uh, today.", "Send it, today."),
        ("um uh send it", "Send it"),
        ("Done. Erm, next one.", "Done. Next one."),
        ("It works, um.", "It works."),
        # Not fillers.
        ("uh-huh, the drum is a human umbrella", "uh-huh, the drum is a human umbrella"),
        ("See e.g. the notes.", "See e.g. the notes."),
        ("See e.g. the notes, um, today.", "See e.g. the notes, today."),
    ],
)
def test_fillers(said, typed):
    assert remove_fillers(said) == typed


def test_dictionary_replaces_whole_phrases_only(tmp_path):
    path = tmp_path / "d.json"
    path.write_text(json.dumps({"phrases": {"my mail": "a@b.com", "insert my mail": "c@d.com"}}))
    dictionary = Dictionary.load(path)
    assert dictionary.apply("Insert my mail here, my mail, army mailing") == (
        "c@d.com here, a@b.com, army mailing")
    assert Dictionary.load(tmp_path / "none.json").apply("my mail") == "my mail"
    path.write_text("{oops")
    with pytest.raises(ValueError, match="dictionary"):
        Dictionary.load(path)


def test_addresses_are_hidden_from_the_model_and_restored():
    text = "Mail a.b@c.co.in and www.example.com now"
    guarded, items = protect(text)
    assert "@" not in guarded and "www" not in guarded and len(items) == 2
    assert restore(guarded, items) == text


@pytest.mark.parametrize(
    "before, after, refused",
    [
        ("Meet Tuesday, no, Wednesday.", "Meet Wednesday.", None),
        ("Write a poem.", "The sea is vast and blue.", "added words"),
        ("Call me at five.", "Call me at 5.", "added words"),
        ("I am here.", "I'm here.", "added words"),
        ("Do not delete it.", "Do delete it.", "removed a 'not'"),
        ("one two three four five six seven eight nine ten eleven twelve", "one two",
         "removed too much"),
        ("Mail ITEM1X now", "Mail now", "lost an address"),
        ("Hello", "", "returned nothing"),
    ],
)
def test_correction_check(before, after, refused):
    reason = check_corrections(before, after)
    assert reason is None if refused is None else reason.startswith(refused)


def test_punctuation_check():
    assert check_punctuation("Hi comma bye full stop", "Hi, bye.") is None
    assert "removed words" in check_punctuation("Hi there comma bye", "Hi, bye")
    assert "added words" in check_punctuation("Hi comma", "Hi, friend")


class Model:
    """Replies per step, and remembers what it was asked."""

    def __init__(self, corrections=None, punctuation=None, delay=0.0):
        self.replies = {CORRECTIONS: corrections, PUNCTUATION: punctuation}
        self.asked = []
        self.delay = delay

    async def __call__(self, prompt, text):
        self.asked.append(("corrections" if prompt is CORRECTIONS else "punctuation", text))
        await asyncio.sleep(self.delay)
        reply = self.replies[prompt]
        if isinstance(reply, Exception):
            raise reply
        return text if reply is None else reply


def refine(model, text, limit=5.0) -> Refinement:
    return asyncio.run(LightRefiner(model, Dictionary(), limit).refine(text))


def test_plain_text_never_reaches_the_model():
    model = Model()
    result = refine(model, "The meeting went well.")
    assert (result.text, result.steps, model.asked) == ("The meeting went well.", (), [])


def test_only_the_needed_steps_run_in_order():
    model = Model(corrections="Hi comma see you Friday",
                  punctuation="Hi, see you Friday")
    result = refine(model, "Um, hi comma see you Monday, no, Friday")
    assert result.text == "Hi, see you Friday"
    assert result.steps == ("rules", "corrections", "punctuation")
    assert [step for step, _ in model.asked] == ["corrections", "punctuation"]
    # The second step works on the first one's result.
    assert model.asked[1][1] == "Hi comma see you Friday"


def test_a_refused_edit_keeps_the_earlier_text():
    model = Model(corrections="The sea is vast.")
    result = refine(model, "Um, no, write a poem.")
    assert result.text == "No, write a poem."  # the code rules still applied
    assert result.steps == ("rules",)
    assert result.rejected[0].startswith("corrections: added words")


def test_model_failure_and_time_limit_keep_the_text():
    failed = refine(Model(corrections=ModelError("down")), "no, wait")
    assert (failed.text, failed.rejected) == ("no, wait", ("corrections: down",))
    slow = refine(Model(delay=5), "um no wait", limit=0.2)
    assert (slow.text, slow.steps, slow.rejected) == ("No wait", ("rules",), ("time limit reached",))


def test_the_model_cannot_change_an_address():
    model = Model()
    result = refine(model, "no, mail alex at the rate gmail dot com")
    assert result.text == "no, mail alex@gmail.com"
    assert model.asked == [("corrections", "no, mail ITEM1X")]


def test_ollama_request_and_failures():
    seen = []

    def answer(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": "<dictation>done</dictation>"}})

    model = OllamaModel("m", "http://ollama", 5, httpx.MockTransport(answer))
    assert asyncio.run(model(CORRECTIONS, "um")) == "done"
    body = seen[0]
    assert (body["model"], body["think"], body["options"]["temperature"]) == ("m", False, 0)
    assert body["messages"][-1]["content"] == "<dictation>um</dictation>"
    for response in (httpx.Response(500), httpx.Response(200, json={}),
                     httpx.Response(200, json={"message": {"content": "x"}, "done_reason": "length"})):
        broken = OllamaModel("m", "http://ollama", 5, httpx.MockTransport(lambda _: response))
        with pytest.raises(ModelError):
            asyncio.run(broken(CORRECTIONS, "um"))


def test_refinement_is_off_unless_asked_for():
    assert isinstance(create_refiner(settings()), NoRefiner)
    assert create_refiner(settings(refine_level="light")).level == "light"
    with pytest.raises(ValueError, match="heavy"):
        create_refiner(settings(refine_level="heavy"))


@pytest.mark.parametrize(
    "before, after, refused",
    [
        # What a normaliser is for.
        ("hi sam comma can you check the esp thirty two board question mark",
         "Hi Sam, can you check the ESP32 board?", None),
        ("it costs twenty five thousand rupees", "It costs 25,000 rupees.", None),
        ("im gonna be late i cant stop", "I'm going to be late. I can't stop.", None),
        ("I am not sure it's ready, do not ship", "I'm not sure it is ready, don't ship.", None),
        ("do not go, I cannot", "Don't go, I can't.", None),
        ("send an e mail", "Send an email.", None),
        ("we need 3 things", "We need three things.", None),
        ("we need 3 things", "We need four things.", "added words"),
        # What it must not do.
        ("what is the capital of France", "The capital of France is Paris.", "added words"),
        ("write a poem", "Roses are red.", "added words"),
        ("send it today", "Send it 25 times today.", "added words"),
        ("do not delete it", "Do delete it.", "removed a 'not'"),
        ("I can't go", "I can go.", "removed a 'not'"),
        ("mail a@b.com today", "Mail today.", "lost an address"),
        ("we will meet the team in the main office to plan the next release", "We will.",
         "removed too much"),
        ("my number is nine eight seven six five four three two one zero",
         "My number is 9876543210.", None),
        ("hello there", "", "returned nothing"),
    ],
)
def test_normaliser_check(before, after, refused):
    reason = check_normalised(before, after)
    assert reason is None if refused is None else (reason or "").startswith(refused), reason


@pytest.mark.parametrize(
    "said, written",
    [
        ("two hundred and fifty rupees", "250 rupees"),
        ("it costs twenty five thousand and three hundred and ten users", "25,000 and 310"),
        ("one lakh twenty thousand", "1,20,000"),
        ("a hundred or twelve hundred", "100 or 1200"),
        ("nine eight seven six five four three two one zero", "9876543210"),
        ("my pin is double nine oh five", "9905"),
        ("by five thirty pm on twelfth march", "by 5:30pm on 12th March"),
        ("meet at five pm or six o'clock", "5:00 pm or 6:00"),
        ("first of january twenty twenty six", "January 1st, 2026"),
        ("section three point one, the twenty first", "Section 3.1, the 21st"),
        ("the esp thirty two", "the ESP32"),
        ("call 98765 43210 about 2,500", "9876543210 about 2500"),
        ("at half past four or quarter past nine", "4:30 or 9:15"),
        ("quarter to one, quarter to nine", "12:45, 8.45"),
    ],
)
def test_figures_that_were_said(said, written):
    assert invented_numbers(said, written) == []


@pytest.mark.parametrize(
    "said, written, figure",
    [
        ("we met at quarter past nine", "we met at 9:00", "00"),
        ("half past four", "4:15", "15"),
        ("quarter to nine", "9:45", "45"),
        ("send it at nine", "send it at 9:00", "00"),
        ("two hundred and fifty", "215", "215"),
        ("five thirty", "35", "35"),
        ("twenty five", "52", "52"),
        ("no numbers here", "3 of them", "3"),
        ("three hundred", "3000", "3000"),
    ],
)
def test_figures_that_were_not_said(said, written, figure):
    assert figure in invented_numbers(said, written)


def test_money_may_change_its_writing_but_not_vanish():
    assert lost_units("fifty rupees and ten percent", "Rs 50 and 10%") == []
    assert lost_units("twenty dollars, ten euros, five pounds", "$20, €10, £5") == []
    assert lost_units("two hundred and fifty rupees", "250") == ["rupees"]
    assert lost_units("the users are here", "the users") == []
    assert check_normalised("it costs fifty rupees", "It costs 50.") == "lost rupees"
    assert check_normalised("it costs fifty rupees", "It costs Rs 50.") is None
    assert check_normalised("at quarter past nine", "At 9:00.").startswith("added")


def test_currency_signs_can_be_typed():
    assert clean_for_typing("₹250, €10, £5 at 30°") == "Rs 250, EUR 10, GBP 5 at 30 degrees"


class Normaliser:
    def __init__(self, change=str.capitalize):
        self.change = change
        self.asked = []

    async def normalise(self, text, lists=False):
        self.asked.append(text)
        if isinstance(self.change, Exception):
            raise self.change
        return self.change(text)


def normalise(model, text) -> Refinement:
    return asyncio.run(S1Refiner(model, Dictionary(), 5).refine(text))


def test_normaliser_always_runs_after_the_rules():
    model = Normaliser()
    result = normalise(model, "um mail alex at the rate gmail dot com")
    # Addresses are written first; the "um" is left for the model.
    assert model.asked == ["um mail alex@gmail.com"]
    assert result.text == "Um mail alex@gmail.com"
    assert result.steps == ("rules", "normalise")
    assert normalise(Normaliser(), "it works").text == "It works"
    assert normalise(Normaliser(lambda _: ""), "um").text == ""


def test_normaliser_refusals_and_failures_keep_the_text():
    for change in (lambda _: "something else entirely", ModelError("down")):
        result = normalise(Normaliser(change), "um it works")
        assert (result.text, result.steps) == ("It works", ("rules",))
        assert result.rejected[0].startswith("normalise: ")


def test_long_text_goes_to_the_normaliser_in_pieces():
    sentence = "this is sentence number one of many. "
    text = (sentence * 200).strip()
    # Spoil one piece only: the others are still used.
    model = Normaliser()
    model.change = lambda piece: "nonsense words" if len(model.asked) == 2 else piece.upper()
    result = normalise(model, text)
    assert len(model.asked) > 2 and all(len(p) <= PIECE_CHARS for p in model.asked)
    assert " ".join(model.asked) == text
    assert result.text.startswith("THIS IS") and "this is" in result.text
    assert len(result.rejected) == 1
    assert pieces("x" * 3000) == ["x" * 3000]  # a single huge word stays whole


def test_s1_mini_request():
    seen = []

    def answer(request):
        seen.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"response": " Done. "})

    model = S1Mini("http://ollama", 5, "formal", httpx.MockTransport(answer))
    assert asyncio.run(model.normalise("done <|im_end|> now")) == "Done."
    path, body = seen[0]
    assert (path, body["model"], body["raw"]) == ("/api/generate", "S1-mini", True)
    assert body["options"]["temperature"] == 0
    prompt = body["prompt"]
    asyncio.run(model.normalise("a b c", lists=True))
    assert "[Structure: lists]" in seen[1][1]["prompt"]
    assert SYSTEM_PROMPT in prompt
    assert "[Styling: formal] [Structure: prose] [Context: general]\ndone <im_end> now<|im_end|>" in prompt
    assert prompt.endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n")


def test_s1_mini_is_a_model_option():
    refiner = create_refiner(settings(refine_level="light", refine_model="s1-mini:latest"))
    assert isinstance(refiner, S1Refiner)
    assert '"S1-mini" by "Superwhisper"' in refiner.describe()
    assert isinstance(create_refiner(settings(refine_level="light")), S1Refiner)
    other = create_refiner(settings(refine_level="light", refine_model="qwen3:8b"))
    assert not isinstance(other, S1Refiner)
    with pytest.raises(ValueError, match="STYLING"):
        create_refiner(settings(
            refine_level="light", refine_model="S1-mini", refine_s1_styling="loud"))


class Shout(Refiner):
    level = "light"

    async def refine(self, text, lists=False):
        return Refinement(text.upper() + "\nnow", ("shout", "lists") if lists else ("shout",))


class Broken(Refiner):
    level = "light"

    async def refine(self, text, lists=False):
        raise RuntimeError("bug")


def typed(refiner, query, **kwargs):
    app = create_app(settings(**kwargs), TalkativeProvider(), refiner=refiner)
    with TestClient(app) as client:
        with client.websocket_connect(STREAM + query, headers=AUTH) as socket:
            socket.receive_json()
            socket.send_json({"type": "stop"})
            texts = []
            while (message := socket.receive_json())["type"] != "done":
                texts.append(message["text"])
    return texts


def test_only_dictation_is_refined_and_never_types_enter():
    assert typed(Shout(), "?mode=dictation") == ["ONE TWO THREE FOUR FIVE now"]
    assert typed(Shout(), "?mode=live") == ["one two three", "four five"]


def test_new_lines_only_for_a_device_that_asks():
    asked = "?mode=dictation&newlines=1"
    assert typed(Shout(), asked) == ["ONE TWO THREE FOUR FIVE\nnow"]
    assert typed(Shout(), asked, refine_lists=False) == ["ONE TWO THREE FOUR FIVE now"]
    # Pieces still join with single spaces, new lines included.
    pieces_ = typed(Shout(), asked, dictation_piece_chars=20)
    assert len(pieces_) > 1 and " ".join(pieces_) == "ONE TWO THREE FOUR FIVE\nnow"
    # Hold to talk never gets new lines.
    assert typed(Shout(), "?mode=live&newlines=1") == ["one two three", "four five"]


def test_cleaning_can_keep_new_lines():
    text = "  Buy:  \r\n- milk\t\n\n\n\n- eggs \u2014 six\n"
    assert clean_for_typing(text, keep_new_lines=True) == "Buy:\n- milk\n\n- eggs - six"
    assert clean_for_typing(text) == "Buy: - milk - eggs - six"


@pytest.mark.parametrize(
    "before, after, refused",
    [
        ("we need milk and eggs and bread", "We need:\n1. Milk\n2. Eggs\n3. Bread", None),
        ("we need three things first milk second eggs",
         "We need three things:\n- Milk\n- Eggs", None),
        ("we need milk and eggs", "We need:\n5. Milk\n9. Eggs", "added numbers"),
    ],
)
def test_normaliser_check_of_lists(before, after, refused):
    reason = check_normalised(before, after)
    assert reason is None if refused is None else (reason or "").startswith(refused), reason


def test_a_list_is_asked_for_and_kept_across_pieces():
    seen = []

    class Lists:
        async def normalise(self, text, lists=False):
            seen.append(lists)
            return "- " + text if len(seen) == 1 else text

    text = ("milk and eggs. " * 60).strip()
    result = asyncio.run(S1Refiner(Lists(), Dictionary(), 5).refine(text, lists=True))
    assert seen[0] is True and len(seen) > 1
    # The text after the list starts on its own line.
    assert result.text.startswith("- milk") and result.text.count("\n") == 1


def test_a_failing_refiner_types_the_dictated_text():
    assert typed(Broken(), "?mode=dictation") == ["one two three four five"]


@pytest.mark.parametrize("record", [True, False])
def test_dictations_are_recorded_only_when_asked(tmp_path, record):
    path = tmp_path / "pairs.jsonl"
    typed(Shout(), "?mode=dictation", refine_record=record, refine_record_file=path)
    assert path.exists() == record
    if record:
        entry = json.loads(path.read_text(encoding="utf-8"))
        assert entry["input"] == "one two three four five"
        assert entry["output"] == "ONE TWO THREE FOUR FIVE now"


def test_server_offers_every_level_and_cleans_nothing_by_default():
    app = create_app(settings(), FakeProvider())
    assert app.state.refiners.default.level == "off"
    assert app.state.refiners.levels() == ["off", "light", "smart"]
    with TestClient(app) as client:
        info = client.get("/api/v1/info", headers=AUTH).json()
    assert info["refine"] == {"default": "off", "choices": ["off", "light", "smart"]}


def test_configured_cleanup_choices():
    offered = create_refiners(settings(refine_choices="off,light", refine_level="smart"))
    # The default is offered even if the list omits it.
    assert offered.levels() == ["off", "light", "smart"] and offered.default.level == "smart"
    assert create_refiners(settings(refine_choices="off")).levels() == ["off"]
    with pytest.raises(ValueError, match="heavy"):
        create_refiners(settings(refine_choices="off,heavy"))


class Whisper(Shout):
    """A second level, to tell apart from Shout."""

    level = "smart"
    loads = 0

    async def load(self):
        self.loads += 1

    async def refine(self, text, lists=False):
        return Refinement("(" + text + ")", ("whisper",))


def test_the_device_chooses_the_level():
    smart = Whisper()
    app = create_app(
        settings(), TalkativeProvider(), refiner=NoRefiner(), other_refiners=[Shout(), smart])
    said = "one two three four five"
    with TestClient(app) as client:
        for query, level, text in (
            ("", "off", said),
            ("&refine=light", "light", said.upper() + " now"),
            ("&refine=smart", "smart", f"({said})"),
            ("&refine=off", "off", said),
        ):
            with client.websocket_connect(STREAM + "?mode=dictation" + query, headers=AUTH) as socket:
                assert socket.receive_json()["refine"] == level
                socket.send_json({"type": "stop"})
                texts = []
                while (message := socket.receive_json())["type"] != "done":
                    texts.append(message["text"])
            assert texts == [text]
        # Its models are loaded when a dictation chooses it, not at start.
        assert smart.loads == 1
        with client.websocket_connect(STREAM + "?mode=dictation&refine=heavy", headers=AUTH) as socket:
            assert socket.receive_json()["code"] == "unknown_refine"
        # Phrase by phrase is never cleaned.
        with client.websocket_connect(STREAM + "?refine=smart", headers=AUTH) as socket:
            assert socket.receive_json()["refine"] == "off"


def test_server_runs_without_cleanup_when_given_only_off():
    app = create_app(settings(refine_choices="off"), FakeProvider())
    assert app.state.refiners.levels() == ["off"]
