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


def test_unknown_workbench_says_nothing():
    assert missing_tool("PartDesign_Pocket", "", False) is None


class GroupButton(Widget):
    def __init__(self, group, entries):
        super().__init__(command=group)
        self.entries = entries

    def menu(self):
        return NS(actions=lambda: [NS(objectName=lambda n=n: n, text=lambda t=t: t) for n, t in self.entries])


def test_tool_inside_a_drop_down_highlights_the_group_button(monkeypatch):
    group = GroupButton("Sketcher_CompCreateConic", [("Sketcher_CreateCircle", "&Circle"),
                                                     ("Sketcher_CreateEllipseByCenter", "Ellipse")])
    bar = toolbar(monkeypatch, [group], "SketcherWorkbench", editing=True)
    text = bar.set(("Sketcher_CreateCircle", False))
    assert "border" in group.sheet
    assert text == "Circle is in the drop-down of the highlighted button: click the small arrow next to it and choose Circle."


def test_opening_a_sketch_needs_no_open_sketch():
    assert missing_tool("Sketcher_EditSketch", "PartDesignWorkbench", False) is None


def test_workbench_step_highlights_the_selector(monkeypatch):
    selector = Widget(cls="Gui::WorkbenchComboBox")
    bar = toolbar(monkeypatch, [selector], "StartWorkbench")
    assert bar.set(("Std_Workbench", False)) == ""
    assert "border" in selector.sheet


def test_command_publisher_sends_on_connect_and_only_changes_later():
    from cangi_freecad.commands import CommandPublisher
    sent, lists = [], [{"op": "cad_commands", "labels": {"A_B": "B"}, "toolbar": {}}]
    pub = CommandPublisher(sent.append, None, read_fn=lambda mw: dict(lists[-1]))
    pub.publish(force=True)
    pub.publish()
    lists.append({"op": "cad_commands", "labels": {"A_B": "B", "A_C": "C"}, "toolbar": {}})
    pub.publish()
    pub.publish(force=True)
    assert len(sent) == 3


def test_command_publisher_survives_a_failed_read(caplog):
    from cangi_freecad.commands import CommandPublisher
    def boom(mw):
        raise RuntimeError("no main window")
    sent = []
    CommandPublisher(sent.append, None, read_fn=boom).publish(force=True)
    assert sent == [] and "could not read FreeCAD's commands" in caplog.text


def test_tool_without_a_button_on_screen_is_looked_for_again(monkeypatch):
    # a new document: FreeCAD builds the Tasks panel's New Body entry a moment after the step is shown
    button = Widget(command="PartDesign_Body", visible=False)
    button.parent = lambda: None
    bar = toolbar(monkeypatch, [button], "PartDesignWorkbench")
    bar.set(("PartDesign_Body", False))
    assert bar.pending
    button.visible = True
    assert bar.set(("PartDesign_Body", False)) == "" and not bar.pending
    assert "border" in button.sheet
    bar.set(None)
    assert not bar.pending
