"""Run inside the FreeCAD GUI (offscreen is fine): writes every toolbar command of the Part Design,
Part and Sketcher workbenches (also those inside drop-down groups and the sketch edit toolbars) with
its label, tooltip, toolbar and group to the JSON file named by APEX_COMMANDS_OUT, then quits.
Started by tools/update_freecad_commands.py. Leaves edit mode and closes its document unsaved, so
FreeCAD never asks anything."""
import json
import os
import time

import FreeCAD
import FreeCADGui as Gui
from PySide import QtWidgets

WORKBENCHES = ("PartDesignWorkbench", "PartWorkbench", "SketcherWorkbench")


def pump(n=20):
    for _ in range(n):
        QtWidgets.QApplication.processEvents()
        time.sleep(0.02)


def collect(main_window, out):
    for toolbar in main_window.findChildren(QtWidgets.QToolBar):
        for button in toolbar.findChildren(QtWidgets.QToolButton):
            action = button.defaultAction()
            if action is None:
                continue
            entries = [(action, None)]
            if button.menu():
                entries += [(a, action.objectName()) for a in button.menu().actions()]
            for act, group in entries:
                name = act.objectName()
                if not name or "_" not in name or name.startswith("qt_") or name in out:
                    continue
                info = {}
                try:
                    command = Gui.Command.get(name)
                    info = command.getInfo() if command else {}
                except Exception:
                    pass
                out[name] = {"label": (info.get("menuText") or act.text()).replace("&", "").strip(),
                             "tip": (info.get("toolTip") or act.toolTip() or "").strip(),
                             "toolbar": toolbar.objectName(), "group": group}


def main():
    main_window = Gui.getMainWindow()
    out = {}
    doc = FreeCAD.newDocument("ApexCommands")
    try:
        for wb in WORKBENCHES:
            Gui.activateWorkbench(wb)
            pump()
            collect(main_window, out)
        Gui.activateWorkbench("PartDesignWorkbench")
        pump()
        body = doc.addObject("PartDesign::Body", "Body")
        sketch = body.newObject("Sketcher::SketchObject", "Sketch")
        doc.recompute()
        Gui.ActiveDocument.setEdit(sketch.Name)
        pump(40)
        collect(main_window, out)
        Gui.ActiveDocument.resetEdit()
        pump()
    finally:
        FreeCAD.closeDocument(doc.Name)
        pump()
    with open(os.environ["APEX_COMMANDS_OUT"], "w", encoding="utf-8") as f:
        json.dump({"freecad": FreeCAD.Version()[:3], "commands": out}, f)
    main_window.close()


main()
