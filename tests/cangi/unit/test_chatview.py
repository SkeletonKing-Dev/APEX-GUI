from cangi_freecad.chatview import current_step, goto_index, render

STATE = {"status": {"state": "idle"}, "active": {"turn": 2, "index": 1, "total": 3, "title": "Plate"},
         "turns": [{"id": 1, "role": "user", "text": "make a <plate>", "origin": "dashboard"},
                   {"id": 2, "role": "assistant", "kind": "plan", "title": "Plate",
                    "steps": [{"instruction": "Sketch"}, {"instruction": "Rectangle"}, {"instruction": "Pad"}],
                    "sources": [{"title": "Sketcher workbench"}]}]}


def test_render_marks_done_current_and_links_steps():
    html = render(STATE)
    assert "make a &lt;plate&gt;" in html and "dashboard:" in html
    assert "&#10003; Sketch" in html and "<b>&#9654; Rectangle</b>" in html
    assert "href='goto:2'" in html and "Sources: Sketcher workbench" in html


def test_render_empty_and_thinking():
    assert "Ask for help" in render(None)
    assert "Thinking" in render({"turns": [], "status": {"state": "thinking"}})


def test_current_step_and_links():
    assert current_step(STATE) == ("Step 2 of 3 · Plate", "Rectangle")
    assert current_step({"active": None}) is None
    assert goto_index("goto:4") == 4 and goto_index("http://x") is None and goto_index("goto:x") is None
