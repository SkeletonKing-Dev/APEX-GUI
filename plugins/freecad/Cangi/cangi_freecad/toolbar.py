import logging

from .qt import QtWidgets
from .hud_colors import DEFAULT_TOOL, rgb
from .taskpanel import in_task_panel
from .toolhint import grouped_tool, hidden_tool, missing_tool

log = logging.getLogger("cangi.toolbar")

STYLE_STRONG = "border: 2px solid %s; background: rgba(%d, %d, %d, 60);"
STYLE_SUBTLE = "border: 1px solid rgba(%d, %d, %d, 140);"
# The style is scoped to the highlighted widget by a property: a bare style sheet would also colour the
# widget's hover tooltip, which inherits it.
PROPERTY = "apexHighlight"
SCOPED = '*[apexHighlight="true"] { %s }'

# Not a FreeCAD command: the guide's id for "the workbench drop-down" (apex.guide.catalog).
WORKBENCH_SELECTOR = "Std_Workbench"

# The workbench selector: a combo box (default) or a tab bar, depending on the user's preferences.
SELECTOR_CLASSES = ("Gui::WorkbenchComboBox", "Gui::WorkbenchTabWidget")


def _active_workbench():
    try:
        import FreeCADGui as Gui
        return Gui.activeWorkbench().name()
    except Exception:
        return ""


def _editing_sketch():
    try:
        import FreeCADGui as Gui
        vp = Gui.ActiveDocument.getInEdit() if Gui.ActiveDocument else None
        return vp is not None and vp.Object.TypeId == "Sketcher::SketchObject"
    except Exception:
        return False


def _menu_entry(button, command):
    """The text of command in the button's drop-down menu, or None."""
    try:
        menu = button.menu()
        if menu is None:
            return None
        for action in menu.actions():
            if action.objectName() == command:
                return action.text().replace("&", "").rstrip(". ") or command
    except Exception:
        return None
    return None


class ToolbarHighlight:
    """Outlines the toolbar buttons of a FreeCAD command and restores them afterwards.

    When no button of the command is visible, it outlines the workbench selector instead if the
    command lives in another workbench, and set() returns a message for the dock."""

    def __init__(self, main_window, workbench=_active_workbench, editing=_editing_sketch):
        self.main_window = main_window
        self._workbench = workbench
        self._editing = editing
        self._styled = {}
        self.color = DEFAULT_TOOL
        self._outlines = None
        self._last = None
        # True while the step's tool has no button on screen: FreeCAD may still be building it (the
        # Tasks panel's New Body entry and the Part Design toolbars appear only after a new document),
        # so the HUD checks again shortly.
        self.pending = False

    def set(self, tool):
        """tool is (command name, subtle) or None. Returns a message for the dock, or ""."""
        self._restore()
        self.pending = False
        if not tool:
            self._last = None
            return ""
        command, subtle = tool
        components = rgb(self.color)
        style = STYLE_SUBTLE % components if subtle else STYLE_STRONG % (self.color, *components)
        if command == WORKBENCH_SELECTOR:
            selectors = self._selectors()
            for widget in selectors:
                self._style(widget, style)
            self.pending = not selectors
            self._report(("selector",), logging.INFO, "step switches workbench; highlighting the workbench "
                         "selector (%d found)", len(selectors))
            return "" if selectors else "Choose the workbench in the workbench drop-down (View > Workbench)."
        buttons, grouped = [], []
        for b in self.main_window.findChildren(QtWidgets.QToolButton):
            action = b.defaultAction()
            if action is not None and action.objectName() == command:
                buttons.append(b)
            else:
                entry = _menu_entry(b, command)
                if entry is not None:
                    grouped.append((b, entry))
        visible = [b for b in buttons if b.isVisible()]
        for button in visible:
            self._style(button, style)
        if visible:
            self._report(("button", command), logging.DEBUG, "highlighting %s (%d button%s)", command,
                         len(visible), "" if len(visible) == 1 else "s")
            return ""
        shown_groups = [(b, entry) for b, entry in grouped if b.isVisible()]
        if shown_groups:
            # FreeCAD 1.x groups tools (Circle, Rectangle, Dimension...) under one button with an arrow.
            button, entry = shown_groups[0]
            self._style(button, style)
            group = button.defaultAction().objectName()
            self._report(("group", command), logging.INFO, "%s is in the drop-down of %s; highlighting that button",
                         command, group)
            return grouped_tool(entry)
        buttons += [b for b, _ in grouped]
        self.pending = True
        workbench = self._workbench()
        hint = missing_tool(command, workbench, self._editing())
        if hint is None:
            menu = self._menu_path(command)
            if not buttons and not menu:
                self._report(("missing", command), logging.INFO,
                             "no button or menu entry for %s in workbench %s; nothing to highlight",
                             command, workbench or "?")
                return ""
            toolbars = sorted({b.parent().objectName() for b in buttons
                               if b.parent() is not None and b.parent().objectName()})
            self._report(("hidden", command), logging.INFO,
                         "%s has no visible button (toolbars %s hidden); pointing to the menu %s", command,
                         ", ".join(toolbars) or "none", " > ".join(menu) or "(none)")
            return hidden_tool(command, toolbars, menu)
        if hint["switch_to"]:
            selectors = self._selectors()
            for widget in selectors:
                self._style(widget, style)
            self._report(("switch", command, workbench), logging.INFO,
                         "%s is not in workbench %s; highlighting the workbench selector (%d found)",
                         command, workbench or "?", len(selectors))
            if not selectors:
                log.warning("workbench selector not found (looked for %s)", ", ".join(SELECTOR_CLASSES))
        else:
            self._report(("edit", command), logging.INFO, "%s needs a sketch in edit mode", command)
        return hint["text"]

    def _menu_path(self, command):
        """Menu titles leading to the command, e.g. ["Part Design", "Create a subtractive feature", "Pocket"]."""
        try:
            menus = self.main_window.findChildren(QtWidgets.QMenu)
            def title(widget):
                return widget.title().replace("&", "")
            for menu in menus:
                action = next((a for a in menu.actions() if a.objectName() == command), None)
                if action is None:
                    continue
                path = [action.text().replace("&", "").rstrip(". "), title(menu)]
                current = menu
                for _ in range(5):
                    parent = next((m for m in menus if current.menuAction() in m.actions()), None)
                    if parent is None:
                        break
                    path.append(title(parent))
                    current = parent
                return [p for p in reversed(path) if p]
        except Exception:
            log.debug("menu lookup for %s failed", command, exc_info=True)
        return []

    def _selectors(self):
        return [w for w in self.main_window.findChildren(QtWidgets.QWidget)
                if w.metaObject().className() in SELECTOR_CLASSES and w.isVisible()]

    def _style(self, widget, style):
        if in_task_panel(widget):
            # Tasks panel entries (New Body, New Sketch) ignore style sheets: draw a frame over them.
            if self._outlines is None:
                from .outline import Outlines
                self._outlines = Outlines()
            self._outlines.color = self.color
            self._outlines.show(widget)
            return
        self._styled[widget] = widget.styleSheet()
        _mark(widget, True)
        widget.setStyleSheet(SCOPED % style)

    def _report(self, key, level, msg, *args):
        """Log once per situation, not on every re-render."""
        if key != self._last:
            self._last = key
            log.log(level, msg, *args)

    def _restore(self):
        for widget, old in self._styled.items():
            try:
                _mark(widget, False)
                widget.setStyleSheet(old)
            except RuntimeError:
                pass
        self._styled = {}
        if self._outlines is not None:
            self._outlines.clear()


def _mark(widget, on):
    try:
        widget.setProperty(PROPERTY, on)
    except AttributeError:
        pass
