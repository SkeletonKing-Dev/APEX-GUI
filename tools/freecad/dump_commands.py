"""Run inside the FreeCAD GUI (offscreen is fine): writes every toolbar command of every built-in
workbench (also those inside drop-down groups and the sketch edit toolbars) with its label, tooltip,
toolbar, group and workbenches to the JSON file named by APEX_COMMANDS_OUT, then quits. Dialogs a
workbench opens on first use (e.g. BIM's setup) are closed automatically.
Started by tools/update_freecad_commands.py. Leaves edit mode and closes its document unsaved, so
FreeCAD never asks anything."""
import json
import os
import time

import FreeCAD
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

SKIP = ("NoneWorkbench", "StartWorkbench")


def pump(n=20):
    for _ in range(n):
        QtWidgets.QApplication.processEvents()
        time.sleep(0.02)


def close_dialogs():
    """Close any modal dialog (a workbench's first-run wizard), so the dump never waits for a click."""
    app = QtWidgets.QApplication.instance()
    for _ in range(5):
        dialog = app.activeModalWidget()
        if dialog is None:
            return
        try:
            dialog.reject() if hasattr(dialog, "reject") else dialog.close()
        except Exception:
            dialog.close()
        app.processEvents()


# Toolbars every workbench has (their Std_ commands are filed under "General").
GLOBAL_TOOLBARS = ("File", "Edit", "Clipboard", "Workbench", "Macro", "View", "Individual Views", "Structure",
                   "Help")


def collect(main_window, out, workbench, toolbars):
    """Commands on the named toolbars (a workbench's own layout; hidden toolbars count too, since a
    user profile may hide them)."""
    for toolbar in main_window.findChildren(QtWidgets.QToolBar):
        if toolbar.objectName() not in toolbars:
            continue
        for button in toolbar.findChildren(QtWidgets.QToolButton):
            action = button.defaultAction()
            if action is None:
                continue
            entries = [(action, None)]
            if button.menu():
                entries += [(a, action.objectName()) for a in button.menu().actions()]
            for act, group in entries:
                name = act.objectName()
                if not name or "_" not in name or name.startswith("qt_"):
                    continue
                owner = "General" if name.startswith("Std_") else workbench
                if name in out:
                    if owner not in out[name]["workbenches"]:
                        out[name]["workbenches"].append(owner)
                    continue
                info = {}
                try:
                    command = Gui.Command.get(name)
                    info = command.getInfo() if command else {}
                except Exception:
                    pass
                out[name] = {"label": (info.get("menuText") or act.text()).replace("&", "").strip(),
                             "tip": (info.get("toolTip") or act.toolTip() or "").strip(),
                             "toolbar": toolbar.objectName(), "group": group, "workbenches": [owner]}


def main():
    main_window = Gui.getMainWindow()
    timer = QtCore.QTimer()
    timer.timeout.connect(close_dialogs)
    timer.start(200)
    out, names, failed = {}, {}, {}
    doc = FreeCAD.newDocument("ApexCommands")
    try:
        for wb in sorted(Gui.listWorkbenches()):
            if wb in SKIP:
                continue
            try:
                Gui.activateWorkbench(wb)
                pump()
                close_dialogs()
                names[wb] = str(getattr(Gui.getWorkbench(wb), "MenuText", "") or wb)
                collect(main_window, out, wb, set(Gui.getWorkbench(wb).listToolbars()))
            except Exception as exc:
                failed[wb] = repr(exc)[:200]
        Gui.activateWorkbench("PartDesignWorkbench")
        pump()
        body = doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        doc.recompute()
        Gui.ActiveDocument.setEdit(sketch.Name)
        pump(40)
        sketch_bars = {t.objectName() for t in main_window.findChildren(QtWidgets.QToolBar) if t.isVisible()}
        collect(main_window, out, "SketcherWorkbench", sketch_bars - set(GLOBAL_TOOLBARS))
        Gui.ActiveDocument.resetEdit()
        pump()
    finally:
        FreeCAD.closeDocument(doc.Name)
        pump()
    with open(os.environ["APEX_COMMANDS_OUT"], "w", encoding="utf-8") as f:
        json.dump({"freecad": FreeCAD.Version()[:3], "commands": out, "workbenches": names, "failed": failed}, f)
    main_window.close()


main()
