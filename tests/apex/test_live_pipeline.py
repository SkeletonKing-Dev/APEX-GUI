"""End to end over TCP: recorded FreeCAD plugin messages -> hub -> brain -> overlay frames -> HUD plan."""
import json
from pathlib import Path

import pytest

from apex.app import ApexApp
from cangi_freecad.plan import plan
from tests.helpers import wait_for

pytestmark = pytest.mark.integration

TRACE = [json.loads(line) for line in
         (Path(__file__).resolve().parent / "fixtures" / "freecad" / "session_trace.jsonl").read_text().splitlines()]


@pytest.fixture
def app(tmp_path):
    a = ApexApp(port=0, tick_s=0.02, record=str(tmp_path / "rec.jsonl"))
    a.start()
    yield a
    a.stop()


def frames_until(client, predicate, limit=60):
    for _ in range(limit):
        frame = client.recv()
        if predicate(frame):
            return frame
    raise AssertionError("no matching frame")


def diag(frame):
    return [s for s in frame["steps"] if s["id"].startswith("diag:")]


def test_recorded_freecad_session_drives_a_scoped_hint(app, connect, tmp_path):
    c = connect(app.hub_address)
    c.send({"platform": "freecad", "op": "diagnostic", "action": "intent",
            "relation": "centered_between_sides", "scoped": False})
    part_a = [m for m in TRACE if m.get("scope", m.get("snapshot", {}).get("scope", {})).get("document") == "PartA"]
    for m in part_a[:7]:
        c.send(dict(m, platform="freecad"))
    frame = frames_until(c, lambda f: any(s["kind"] == "region" for s in diag(f)))
    region = [s for s in diag(frame) if s["kind"] == "region"][0]
    route = region["payload"]["scope"]
    assert (route["document"], route["sketch"]) == ("PartA", "Sketch")

    # The plugin draws it only in the routed sketch and revision.
    here = {"document": "PartA", "sketch": "Sketch", "revision": route["revision"]}
    assert plan(frame["steps"], here)["regions"]
    assert not plan(frame["steps"], dict(here, document="PartB"))["regions"]
    assert not plan(frame["steps"], dict(here, revision=route["revision"] + 1))["regions"]
    assert not plan(frame["steps"], None)["regions"]

    # Render acknowledgement closes the timing loop.
    c.send({"platform": "freecad", "op": "rendered", "finding_id": region["payload"]["finding_id"],
            "t_ns": 0})
    assert wait_for(lambda: len(app.brain.render_acks) == 1)

    # Closing the document clears the hint.
    c.send({"platform": "freecad", "op": "scope_closed",
            "scope": {"epoch": route["epoch"], "document": "PartA", "sketch": None}})
    frames_until(c, lambda f: not diag(f))
    traces = [t for t in app.brain.traces if t["decision"]]
    assert traces[-1]["timings_ms"]["receive_to_decision"] < 1000


def test_guide_ask_without_guide_still_reports_how_to_enable(app, connect):
    c = connect(app.hub_address)
    c.send({"platform": "freecad", "op": "guide", "action": "ask", "text": "help"})
    frame = c.recv()
    assert frame["status"]["state"] == "error" and "--guide" in frame["status"]["text"]
