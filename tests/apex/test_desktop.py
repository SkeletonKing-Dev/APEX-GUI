"""The desktop app's pure modules (no Qt needed) and its independence from the CAD plugins."""
import ast
from pathlib import Path

from apex.desktop.chatview import current_step, goto_index, render
from apex.desktop.frames import session_view, status_text

DESKTOP = Path(__file__).resolve().parents[2] / "src" / "apex" / "desktop"

STATE = {"status": {"state": "idle"}, "active": {"turn": 2, "index": 1, "total": 3, "title": "Plate"},
         "turns": [{"id": 1, "role": "user", "text": "make a <plate>", "origin": "desktop"},
                   {"id": 2, "role": "assistant", "kind": "plan", "title": "Plate",
                    "steps": [{"instruction": "Sketch"}, {"instruction": "Rectangle"}, {"instruction": "Pad"}],
                    "sources": [{"title": "Sketcher workbench"}]}]}
SKETCH = {"document": "Part", "sketch": "Sketch", "revision": 3}


def test_desktop_imports_no_plugin_code():
    for path in DESKTOP.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = ([alias.name for alias in node.names] if isinstance(node, ast.Import) else
                     [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            assert not any(name.split(".")[0] == "cangi_freecad" for name in names), path.name


def test_render_marks_done_current_and_links_steps():
    html = render(STATE, link_color="#145dbd")
    assert "make a &lt;plate&gt;" in html and "<b>You</b>" in html and "APEX GUIDE" in html
    assert "&#10003; Sketch" in html and "<b>&#9654; Rectangle</b>" in html
    assert "href='goto:2' style='text-decoration:none;color:#145dbd'" in html and "Sources: Sketcher workbench" in html


def test_render_empty_and_thinking():
    assert "What are you working on?" in render(None) and "What are you working on?" in render({"turns": []})
    assert "Thinking" in render({"turns": [], "status": {"state": "thinking"}})


def test_current_step_and_links():
    assert current_step(STATE) == ("Step 2 of 3 · Plate", "Rectangle")
    assert current_step({"active": None}) is None
    assert goto_index("goto:4") == 4 and goto_index("http://x") is None and goto_index("goto:x") is None


def test_session_view_takes_the_brains_part_of_a_frame():
    steps = [
        {"kind": "highlight", "payload": {"tool": "Sketcher_CreateCircle"}},
        {"kind": "intent", "payload": {"headline": "Hole stays centred", "scope": dict(SKETCH)}},
        {"kind": "panel", "priority": 2, "payload": {"lines": ["Hole moves", "It will leave the centre."],
                                                     "status": "violated", "finding_id": "f1"}},
        {"kind": "panel", "payload": {"lines": ["Which edge?"], "action": "clarify"}},
    ]
    view = session_view(steps, SKETCH)
    assert view["intent"]["headline"] == "Hole stays centred"
    assert view["hint"] == {"title": "Hole moves", "text": "It will leave the centre.", "status": "violated",
                            "finding_id": "f1"}
    assert view["message"] == {"text": "Which edge?", "action": "clarify"}


def test_session_view_ignores_steps_for_another_sketch_or_an_older_revision():
    routed = [{"kind": "intent", "payload": {"headline": "x", "scope": dict(SKETCH, revision=2)}}]
    assert session_view(routed, SKETCH)["intent"] is None
    assert session_view(routed, dict(SKETCH, sketch="Other", revision=1))["intent"] is None
    assert session_view(routed, None)["intent"] is None
    assert session_view(routed, dict(SKETCH, revision=2))["intent"]["headline"] == "x"


def test_status_text():
    assert status_text({"state": "error", "text": "no model"}) == "Error: no model"
    assert status_text({"state": "thinking", "text": "Planning"}) == "Planning"
    assert status_text({}) == ""
