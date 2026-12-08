"""The AutoCAD plugin's messages (plugins/autocad) through the real core: the plugin needs AutoCAD and
Windows, so a stand-in sends the same lines (Plugin.cs, CadState.cs, Ribbon.cs) and reads the frames
its dock would show (Dock.cs, ChatView.cs)."""
import json
import os
import sys
from pathlib import Path

import pytest

from apex.app import ApexApp
from cangi.normalize import normalize
from tests.helpers import wait_for

pytestmark = pytest.mark.integration

TOOLS = Path(__file__).resolve().parents[2] / "tools"

STATE = {
    "application": "AutoCAD 2025", "active_document": "Drawing1.dwg", "command": "", "space": "Model",
    "selection": [], "modes": {"osnap": True, "osnap_modes": ["Endpoint", "Center"], "ortho": False, "polar": True,
                               "dynamic_input": True, "grid": False, "snap": False},
    "documents": [{"name": "Drawing1.dwg", "label": "Drawing1.dwg", "file": "", "units": "mm", "current_layer": "0",
                   "layers": ["0"], "objects": [], "truncated": 0}],
}

PLAN = json.dumps({"title": "Plate", "steps": [
    {"instruction": "Start Rectangle (type REC).", "tool": "RECTANG", "expect": None},
    {"instruction": "Type 0,0, press Enter, then @80,50 and Enter.", "tool": None,
     "region": {"space": "world", "center": [0, 0], "radius": 5, "label": "first corner"},
     "expect": {"event": "object_created", "type": "polyline"}},
    {"instruction": "Start Circle (type C).", "tool": "CIRCLE"},
]})


@pytest.mark.parametrize("kind, event_type", [
    ("ObjectAppended", "object_created"), ("ObjectModified", "object_modified"), ("ObjectErased", "object_deleted"),
    ("ObjectUnerased", "object_created"), ("CommandWillStart", "command_start"), ("CommandEnded", "command_end"),
    ("DocumentActivated", "document_activated")])
def test_autocad_event_kinds(kind, event_type):
    event = normalize("autocad", {"ts": 1, "kind": kind, "id": "2A1", "type": "polyline"})
    assert (event.event_type, event.entity_type, event.entity_id) == (event_type, "polyline", "2A1")


def frames_until(c, predicate, limit=20):
    for _ in range(limit):
        frame = c.recv()
        if predicate(frame):
            return frame
    raise AssertionError("no matching frame")


def step(frame, kind):
    return next((s["payload"] for s in frame["steps"] if s["kind"] == kind), None)


def test_autocad_plugin_session_through_the_core(connect):
    asked = []

    class Chat:
        def complete(self, messages):
            asked.append(messages)
            return PLAN

    app = ApexApp(port=0, chat=Chat())
    app.start()
    try:
        c = connect(app.hub_address)
        # On connect: the ribbon's commands and the open drawing.
        c.send({"platform": "autocad", "op": "cad_commands", "version": "AutoCAD 2025",
                "labels": {"RECTANG": "Rectangle", "CIRCLE": "Center, Radius", "DIMLINEAR": "Linear"},
                "toolbar": {"RECTANG": ["Rectangle", "Home > Draw"], "MYCMD": ["My Tool", "Add-ins > Mine"]}})
        c.send({"platform": "autocad", "op": "cad_state", "reason": "connect", "state": STATE})
        c.send({"platform": "autocad", "op": "guide", "action": "ask", "text": "draw an 80 by 50 plate"})

        frame = frames_until(c, lambda f: step(f, "panel") is not None)
        assert step(frame, "panel")["lines"] == ["Step 1/3", "Start Rectangle (type REC)."]
        assert step(frame, "highlight")["tool"] == "RECTANG"
        chat = step(frame, "chat")
        assert chat["turns"][0]["origin"] == "autocad" and chat["active"]["platform"] == "autocad"

        # The AutoCAD prompt, tool list and drawing reached the model.
        system, user = asked[0][0]["content"], asked[0][-1]["content"]
        assert "inside AutoCAD" in system and "RECTANG=Rectangle (alias REC)" in system
        assert "DIMLINEAR=Dimension: Linear" in system and "MYCMD" not in system   # retrieved tools only
        assert "Drawing: Drawing1.dwg (units mm, never saved)" in user and "Object Snap on (Endpoint, Center)" in user

        # Next (dock button), then drawing the rectangle completes step 2.
        c.send({"platform": "autocad", "op": "guide", "action": "next"})
        frame = frames_until(c, lambda f: (step(f, "panel") or {}).get("lines", [""])[0] == "Step 2/3")
        assert step(frame, "region") == {"space": "world", "center": [0, 0, 0], "radius": 5, "text": "first corner"}
        c.send({"platform": "autocad", "ts": 1, "kind": "CommandWillStart", "id": "RECTANG", "type": "command",
                "props": {}, "cmd": "RECTANG"})
        c.send({"platform": "autocad", "ts": 2, "kind": "ObjectAppended", "id": "2A1", "type": "polyline",
                "props": {}, "cmd": ""})
        frame = frames_until(c, lambda f: (step(f, "panel") or {}).get("lines", [""])[0] == "Step 3/3")
        assert step(frame, "highlight")["tool"] == "CIRCLE"

        # The changed drawing is diffed into the history.
        drawn = dict(STATE, documents=[dict(STATE["documents"][0], objects=[
            {"name": "2A1", "label": "Polyline 2A1", "type": "polyline", "layer": "0",
             "props": {"vertices": 4, "closed": True, "length": 260.0, "points": "(0, 0) (80, 0) (80, 50) (0, 50)"}}])])
        c.send({"platform": "autocad", "op": "cad_state", "reason": "change", "state": drawn})
        assert wait_for(lambda: app.guide.context.history("autocad"))
        assert app.guide.context.history("autocad") == ["added Polyline 2A1 (2A1) (polyline)"]
        assert "points (0, 0) (80, 0) (80, 50) (0, 50)" in app.guide.context.summary("autocad")
    finally:
        app.stop()


@pytest.mark.skipif(sys.platform != "win32" or os.environ.get("APEX_AUTOCAD_SMOKE") != "1",
                    reason="needs AutoCAD on Windows; opens an AutoCAD window, so only with APEX_AUTOCAD_SMOKE=1")
def test_plugin_in_a_real_autocad():
    sys.path.insert(0, str(TOOLS))
    try:
        import autocad_smoke
    finally:
        sys.path.remove(str(TOOLS))
    acad = os.environ.get("APEX_AUTOCAD") or autocad_smoke.find_acad()
    assert acad, "AutoCAD not found: set APEX_AUTOCAD to acad.exe"
    received, output = autocad_smoke.run(acad, autocad_smoke.build_plugin(acad))
    assert autocad_smoke.check(received) == [], output[-2000:]
