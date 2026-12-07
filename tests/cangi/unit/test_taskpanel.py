"""Task panel fields named by a guide step are outlined; matching is by visible text."""
from cangi_freecad import taskpanel
from cangi_freecad.plan import plan
from cangi_freecad.taskpanel import TaskPanelHighlight, normalize, score


def test_normalize_strips_accelerators_colons_and_markup():
    assert normalize("&OK") == "ok" and normalize(" Length: ") == "length" and normalize("<b>Type</b>") == "type"


def test_score_prefers_exact_then_prefix_then_contains():
    assert score("Length", "Length") == 3
    assert score("Taper", "Taper angle") == 2
    assert score("angle", "Taper angle") == 1
    assert score("OK", "Cancel") == 0 and score("", "x") == 0


class Frames:
    """Records what Outlines would draw a frame over."""
    def __init__(self):
        self.shown = []

    def show(self, widget):
        self.shown.append(widget)

    def clear(self):
        self.shown = []


def test_found_field_is_outlined_and_restored(monkeypatch):
    label, spin, frames = object(), object(), Frames()
    bar = TaskPanelHighlight(None, finder=lambda mw, wanted: [label, spin] if wanted == "Length" else [],
                             outlines=frames)
    monkeypatch.setattr(taskpanel, "_scroll_to", lambda w: None)
    assert bar.set("Length") == "" and not bar.pending
    assert frames.shown == [label, spin]
    bar.set(None)
    assert frames.shown == []


def test_waits_for_the_panel_then_says_where_to_look(monkeypatch):
    bar = TaskPanelHighlight(None, finder=lambda mw, wanted: [])
    monkeypatch.setattr(taskpanel, "dialog_open", lambda mw: False)
    assert bar.set("Length") == "" and bar.pending                     # tool not opened yet: quiet
    monkeypatch.setattr(taskpanel, "dialog_open", lambda mw: True)
    assert bar.set("Length") == 'Look for "Length" in the Tasks panel.' and bar.pending


def test_plan_passes_the_field_label_to_the_hud():
    steps = [{"kind": "field", "priority": 6, "payload": {"label": "Length"}},
             {"kind": "highlight", "priority": 5, "payload": {"tool": "PartDesign_Pad"}}]
    p = plan(steps)
    assert p["field"] == "Length" and p["tool"] == ("PartDesign_Pad", False)
