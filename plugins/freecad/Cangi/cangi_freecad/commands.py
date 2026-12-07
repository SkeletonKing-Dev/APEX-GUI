"""The commands this FreeCAD has, for the guide: {"op": "cad_commands", "version", "labels", "toolbar"}.

Sent on connect and after a workbench switch (a newly loaded workbench adds toolbars). APEX merges it
into its generated command list (apex.guide.catalog.merge_live): the user's own labels win (their
FreeCAD version and language), commands this FreeCAD lacks are dropped, and buttons on the user's
toolbars that the list does not know (addons, custom toolbars) are added.

Reading never switches the user's workbench or opens anything, so it sees what FreeCAD has loaded:
  - labels from the command registry (the GUI modules of Part, Sketcher and Part Design are imported
    so their commands are registered);
  - the toolbar layout of every workbench loaded in this session (hidden toolbars too), with the
    entries of drop-down groups;
  - the buttons on the toolbars that exist now (also addon and custom toolbars).
The list grows as the user opens workbenches and sketches; the plugin resends it then. The full list
for a fresh session comes from APEX's generated base list (tools/update_freecad_commands.py), which
switches workbenches in a throwaway FreeCAD instead.
"""
import logging

log = logging.getLogger("cangi.commands")

PREFIXES = ("PartDesign_", "Sketcher_", "Part_", "Std_")
GUI_MODULES = ("PartGui", "SketcherGui", "PartDesignGui")
MAX_TOOLBAR = 400
# Generic buttons (cut, copy, macros, tree view...): APEX's list already has the useful Std ones.
SKIP_ON_TOOLBARS = ("qt_", "Std_")


def _clean(text):
    return (text or "").replace("&", "").strip()


def registry_labels():
    """{command id: menu text} for the registered commands with the guide's prefixes."""
    import FreeCADGui as Gui
    for module in GUI_MODULES:
        try:
            __import__(module)
        except Exception:
            log.debug("cannot import %s", module, exc_info=True)
    out = {}
    for name in Gui.listCommands():
        if not name.startswith(PREFIXES) or "_Comp" in name:
            continue
        try:
            label = _clean(Gui.Command.get(name).getInfo().get("menuText"))
        except Exception:
            continue
        if label:
            out[name] = label
    return out


def toolbar_buttons(main_window):
    """{command id: [label, toolbar]} for every toolbar button and drop-down entry that exists now."""
    from .qt import QtWidgets
    out = {}
    for toolbar in main_window.findChildren(QtWidgets.QToolBar):
        for button in toolbar.findChildren(QtWidgets.QToolButton):
            action = button.defaultAction()
            if action is None:
                continue
            actions = [action] + (list(button.menu().actions()) if button.menu() else [])
            for act in actions:
                name = act.objectName()
                if (name and "_" in name and not name.startswith(SKIP_ON_TOOLBARS) and "_Comp" not in name
                        and name not in out):
                    label = _clean(act.text())
                    if label:
                        out[name] = [label, toolbar.objectName()]
            if len(out) >= MAX_TOOLBAR:
                return out
    return out


def group_entries(name):
    """Command ids inside a drop-down group command (empty until FreeCAD has created the group)."""
    import FreeCADGui as Gui
    try:
        actions = Gui.Command.get(name).getAction()
    except Exception:
        return []
    return [a.objectName() for a in actions or [] if a.objectName()]


def workbench_toolbars():
    """{command id: toolbar} from the toolbar layout of every loaded workbench (hidden toolbars too)."""
    import FreeCADGui as Gui
    out = {}
    for name in Gui.listWorkbenches():
        try:
            items = Gui.getWorkbench(name).getToolbarItems()   # fails for workbenches not loaded yet
        except Exception:
            continue
        for toolbar, commands in items.items():
            for command in commands:
                for entry in ([command] + group_entries(command)) if "_Comp" in command else [command]:
                    if "_" in entry and "_Comp" not in entry and not entry.startswith(SKIP_ON_TOOLBARS):
                        out.setdefault(entry, toolbar)
    return out


def _label_of(name):
    import FreeCADGui as Gui
    try:
        return _clean(Gui.Command.get(name).getInfo().get("menuText"))
    except Exception:
        return ""


def read(main_window):
    import FreeCAD
    labels = registry_labels()
    toolbar = toolbar_buttons(main_window)
    for name, bar in workbench_toolbars().items():
        if name not in toolbar and len(toolbar) < MAX_TOOLBAR:
            label = labels.get(name) or _label_of(name)
            if label:
                toolbar[name] = [label, bar]
    return {"op": "cad_commands", "version": ".".join(FreeCAD.Version()[:3]), "labels": labels, "toolbar": toolbar}


class CommandPublisher:
    """Sends the command list when APEX connects and when it may have grown (workbench switch)."""

    def __init__(self, send, main_window, read_fn=read):
        self._send = send
        self._main_window = main_window
        self._read = read_fn
        self._last = None

    def publish(self, force=False):
        try:
            message = self._read(self._main_window)
        except Exception:
            log.warning("could not read FreeCAD's commands", exc_info=True)
            return
        if not force and message == self._last:
            return
        self._last = message
        self._send(message)
        log.debug("command list sent: %d labels, %d toolbar buttons", len(message["labels"]), len(message["toolbar"]))
