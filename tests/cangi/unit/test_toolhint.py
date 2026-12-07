"""What the dock says when a guide step's tool button is not on screen."""
import sys
from types import SimpleNamespace as NS

from cangi_freecad.toolhint import missing_tool


def test_tool_in_another_workbench_asks_to_switch():
    hint = missing_tool("PartDesign_Pocket", "StartWorkbench", False)
    assert hint["switch_to"] == "PartDesignWorkbench"
    assert "Part Design workbench" in hint["text"] and "(now: Start)" in hint["text"]


def test_sketcher_tool_without_open_sketch_asks_to_open_it():
    hint = missing_tool("Sketcher_CreateCircle", "PartDesignWorkbench", False)
    assert hint["switch_to"] is None
    assert "Double-click the sketch" in hint["text"]


def test_new_sketch_needs_no_open_sketch():
    assert missing_tool("Sketcher_NewSketch", "PartDesignWorkbench", False) is None
    assert missing_tool("Sketcher_NewSketch", "StartWorkbench", False)["switch_to"] == "PartDesignWorkbench"


def test_right_place_or_unknown_tool_gives_nothing():
    assert missing_tool("Sketcher_CreateCircle", "SketcherWorkbench", True) is None
    assert missing_tool("Std_ViewFitAll", "StartWorkbench", False) is None


class Widget:
    def __init__(self, cls="QToolButton", command=None, visible=True):
        self.cls, self.command, self.visible, self.sheet = cls, command, visible, ""

    def defaultAction(self):
        return NS(objectName=lambda: self.command) if self.command else None

    def isVisible(self):
        return self.visible

    def metaObject(self):
        return NS(className=lambda: self.cls)

    def styleSheet(self):
        return self.sheet

    def setStyleSheet(self, sheet):
        self.sheet = sheet


class Window:
    def __init__(self, widgets):
        self.widgets = widgets

    def findChildren(self, cls):
        return [w for w in self.widgets if cls.__name__ == "QWidget" or w.cls == cls.__name__]


def toolbar(monkeypatch, widgets, workbench, editing=False):
    qt = NS(QtWidgets=NS(QToolButton=type("QToolButton", (), {}), QWidget=type("QWidget", (), {}),
                         QMenu=type("QMenu", (), {})))
    monkeypatch.setitem(sys.modules, "cangi_freecad.qt", qt)
    monkeypatch.delitem(sys.modules, "cangi_freecad.toolbar", raising=False)
    from cangi_freecad.toolbar import ToolbarHighlight
    return ToolbarHighlight(Window(widgets), workbench=lambda: workbench, editing=lambda: editing)


def test_visible_button_is_highlighted(monkeypatch):
    button = Widget(command="PartDesign_Pocket")
    bar = toolbar(monkeypatch, [button], "PartDesignWorkbench")
    assert bar.set(("PartDesign_Pocket", False)) == ""
    assert "border" in button.sheet
    bar.set(None)
    assert button.sheet == ""


def test_missing_button_highlights_the_workbench_selector(monkeypatch, caplog):
    selector = Widget(cls="Gui::WorkbenchComboBox")
    hidden = Widget(command="PartDesign_Pocket", visible=False)
    bar = toolbar(monkeypatch, [selector, hidden], "StartWorkbench")
    with caplog.at_level("INFO", logger="cangi.toolbar"):
        text = bar.set(("PartDesign_Pocket", False))
        bar.set(("PartDesign_Pocket", False))
    assert "Part Design" in text and "border" in selector.sheet and hidden.sheet == ""
    assert len([r for r in caplog.records if "workbench selector" in r.message]) == 1   # logged once


def test_hidden_button_points_to_the_menu():
    from cangi_freecad.toolhint import hidden_tool
    text = hidden_tool("PartDesign_Pocket", ["Part Design Modeling Features"],
                       ["Part Design", "Create a subtractive feature", "Pocket"])
    assert "toolbar Part Design Modeling Features is hidden" in text
    assert text.endswith("Use the menu Part Design > Create a subtractive feature > Pocket instead.")
    assert hidden_tool("X_Y", [], []) == "The Y button is not shown."
