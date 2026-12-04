"""The step log: every node that runs shows up, in order, with its time."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.refine.light import LightRefiner, S1Refiner
from app.refine.llm import ModelError
from app.refine.rules import Dictionary
from app.refine.smart import SmartRefiner
from app.refine.trace import route_problems, summary, without_words
from test_api import AUTH, STREAM, TalkativeProvider, settings
from test_refine import Model, Normaliser
from test_smart import SAID, Fake, claim, choice

REPORT = Path(__file__).resolve().parent.parent / "tools" / "graph_report.py"


def light():
    return S1Refiner(Normaliser(lambda text: text), Dictionary(), 5)


def smart(model, text=SAID, lists=True, limit=5.0, review=True):
    refiner = SmartRefiner(
        model, light(), Dictionary(), limit, reviewer=model if review else None)
    return asyncio.run(refiner.refine(text, lists))


def record(result, level="smart", lists=True, review=True):
    return {"time": "2026-01-01T10:00:00", "level": level, "lists": lists, "review": review,
            "seconds": 1.0, "characters": [10, 10], "nodes": list(result.trace)}


def path(result, graph="smart"):
    return [step["node"] for step in result.trace if step["graph"] == graph]


def test_every_step_is_listed_with_time_decision_and_texts():
    result = smart(Fake(classify=choice("email", "finance", True)))
    assert path(result, "light") == []  # nothing needed it
    assert path(result) == ["classify", "rewrite", "review", "layout"]
    steps = {s["node"]: s for s in result.trace}
    assert steps["classify"]["outcome"] == "email/finance, list"
    assert steps["review"]["outcome"] == "accepted" and steps["layout"]["outcome"] == "done"
    assert all(isinstance(s["seconds"], float) for s in result.trace)
    # What a prompt is improved from.
    assert steps["classify"]["detail"]["input"] == steps["rewrite"]["detail"]["input"]
    assert steps["rewrite"]["detail"]["model_output"].startswith("Hi John")
    assert steps["rewrite"]["detail"]["asked_as"] == "email/finance"
    assert "model_output" in steps["layout"]["detail"]
    assert route_problems(record(result)) == []
    line = summary(result.trace)
    assert line.startswith("smart: classify [email/finance, list] ")


@pytest.mark.parametrize(
    "model, options, expected",
    [
        (Fake(), {}, ["classify", "rewrite", "review", "layout"]),
        (Fake(classify=choice("message")), {}, ["classify", "rewrite", "review"]),
        (Fake(), {"lists": False}, ["classify", "rewrite", "review"]),
        (Fake(), {"review": False}, ["classify", "rewrite", "layout"]),
        (Fake(classify="not json"), {}, ["classify", "rewrite", "review"]),
        (Fake(rewrite=["Hi John, thanks."]), {}, ["classify", "rewrite", "second", "layout"]),
        (Fake(review=[claim("not_corrected", "Friday")]), {},
         ["classify", "rewrite", "review", "second", "layout"]),
        (Fake(review=[ModelError("down")]), {}, ["classify", "rewrite", "review", "layout"]),
        (Fake(layout="other words"), {}, ["classify", "rewrite", "review", "layout"]),
        (Fake(delay="review"), {"limit": 0.5}, ["classify", "rewrite", "review"]),
        (Fake(), {"text": "yes thank you"}, ["skipped"]),
    ],
)
def test_each_route_is_logged_and_judged_right(model, options, expected):
    result = smart(model, **options)
    assert path(result) == expected
    flags = {k: v for k, v in options.items() if k in ("lists", "review")}
    assert route_problems(record(result, **flags)) == [], summary(result.trace)


def test_a_step_stopped_by_the_time_limit_shows():
    result = smart(Fake(delay="rewrite"), limit=0.5)
    step = next(s for s in result.trace if s["node"] == "rewrite")
    assert step["outcome"] == "cut short"
    # The light level is then run for something to type.
    assert path(result, "light") == ["rules", "normalise"]
    assert step["seconds"] > 0.1


def test_wrong_routes_are_found():
    good = record(smart(Fake()))
    steps = good["nodes"]
    second = record(smart(Fake(rewrite=["Hi John, thanks."])))
    assert route_problems(good) == route_problems(second) == []
    light_steps = [s for s in second["nodes"] if s["graph"] == "light"]
    for nodes in (
        steps[:-1],  # the layout was skipped
        steps[:2] + steps[3:],  # the review was skipped
        light_steps + steps,  # a second pass nobody needed
        [s for s in second["nodes"] if s["graph"] == "smart"],  # the second pass ran nothing
    ):
        assert route_problems({**good, "nodes": nodes}), nodes
    assert route_problems({**good, "level": "light"})


def test_light_steps_for_a_general_model():
    refiner = LightRefiner(Model(corrections="see you Friday"), Dictionary(), 5)
    result = asyncio.run(refiner.refine("um see you Monday, no, Friday"))
    assert path(result, "light") == ["rules", "corrections"]
    assert result.trace[1]["detail"]["model_output"] == "see you Friday"
    assert route_problems(record(result, level="light")) == []


def test_reasons_lose_their_words_when_not_recording():
    result = smart(Fake(review=[claim("not_corrected", "Friday")]))
    plain = without_words(result.trace)
    assert all("detail" not in step for step in plain)
    text = json.dumps(plain)
    assert "Friday" not in text and "report" not in text
    assert "refused: review: not corrected" in text


@pytest.mark.parametrize("recording", [True, False])
def test_the_server_writes_the_step_log(tmp_path, recording):
    log_file = tmp_path / "graph.jsonl"
    app = create_app(
        settings(refine_trace=True, refine_trace_file=log_file, refine_record=recording,
                 refine_record_file=tmp_path / "pairs.jsonl"),
        TalkativeProvider(), refiner=light())
    with TestClient(app) as client:
        with client.websocket_connect(STREAM + "?mode=dictation", headers=AUTH) as socket:
            socket.receive_json()
            socket.send_json({"type": "stop"})
            while socket.receive_json()["type"] != "done":
                pass
    entry = json.loads(log_file.read_text(encoding="utf-8"))
    assert entry["level"] == "light" and entry["lists"] is False
    assert [s["node"] for s in entry["nodes"]] == ["rules", "normalise"]
    assert entry["characters"][0] == len("one two three four five")
    assert ("one two three" in log_file.read_text(encoding="utf-8")) == recording
    assert route_problems(entry) == []

    def report(*options):
        return subprocess.run(
            [sys.executable, str(REPORT), "--file", str(log_file), *options],
            capture_output=True, text=True, check=True).stdout

    assert "wrong routes: none" in report() and "light normalise" in report()
    assert "rules [" in report("--runs", "5")
    expected = "one two three" if recording else "recording was off"
    assert expected in report("--node", "normalise")
