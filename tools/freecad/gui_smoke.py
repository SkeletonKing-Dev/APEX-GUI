"""GUI smoke test: run inside the FreeCAD GUI (offscreen is fine) against a running `apex run`.

    APEX_SMOKE_PORT=8765 APEX_PLUGIN_PATH=plugins/freecad/Cangi FreeCAD tools/freecad/gui_smoke.py

Opens a document with a box, starts the plugin, opens a sketch in edit mode, draws the defect fixture step by step, waits for
the brain's hint to be drawn in the 3D view and the dock, then resizes, undoes, leaves edit mode
and writes a JSON report to APEX_SMOKE_REPORT. Does not save any document.
"""
import json
import os
import sys
import time
import traceback

report = {"ok": False, "steps": []}


def log(step, **kw):
    report["steps"].append(dict(kw, step=step, t=time.monotonic()))


def shot(hud, name):
    """Save a picture of the APEX dock when APEX_SMOKE_SHOTS names a folder."""
    folder = os.environ.get("APEX_SMOKE_SHOTS")
    if folder:
        os.makedirs(folder, exist_ok=True)
        from PySide import QtWidgets
        hud.dock.setFloating(True)
        hud.dock.resize(400, 900)
        for _ in range(5):
            QtWidgets.QApplication.instance().processEvents()
            time.sleep(0.05)
        hud.dock.grab().save(os.path.join(folder, "dock-%s.png" % name))


def main():
    sys.path.insert(0, os.environ["APEX_PLUGIN_PATH"])
    import FreeCAD
    import FreeCADGui as Gui
    import Part
    import Sketcher
    from PySide import QtCore, QtWidgets
    import cangi_freecad
    V = FreeCAD.Vector
    app = QtWidgets.QApplication.instance()

    def pump(seconds, until=None):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents(QtCore.QEventLoop.AllEvents, 50)
            if until and until():
                return True
            time.sleep(0.02)
        return bool(until and until())

    # A model that is already open when the plugin connects: the guide must still know about it.
    existing = FreeCAD.newDocument("Existing")
    existing.addObject("Part::Box", "Box")
    existing.recompute()
    cangi_freecad.start(port=int(os.environ["APEX_SMOKE_PORT"]))
    hud = cangi_freecad._running["hud"]
    publisher = cangi_freecad._running["publisher"]
    connected = pump(10.0, until=lambda: publisher._last is not None)
    log("connected, CAD state sent", sent=connected)
    doc = FreeCAD.newDocument("SmokePart")
    sk = doc.addObject("Sketcher::SketchObject", "Sketch")
    doc.recompute()
    Gui.ActiveDocument.setEdit(sk.Name)
    pump(1.0)
    log("edit", in_edit=bool(Gui.ActiveDocument.getInEdit()))

    def tx(name, fn):
        doc.openTransaction(name)
        fn()
        doc.commitTransaction()
        doc.recompute()
        pump(0.8)

    pts = [V(0, 0, 0), V(80, 0, 0), V(80, 50, 0), V(0, 50, 0)]

    def rect():
        for i in range(4):
            sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
        for i in range(4):
            sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
        for i, t in ((0, "Horizontal"), (2, "Horizontal"), (1, "Vertical"), (3, "Vertical")):
            sk.addConstraint(Sketcher.Constraint(t, i))
        sk.addConstraint(Sketcher.Constraint("Coincident", 0, 1, -1, 1))
        sk.renameConstraint(sk.addConstraint(Sketcher.Constraint("DistanceX", 0, 1, 0, 2, 80.0)), "Width")
        sk.addConstraint(Sketcher.Constraint("DistanceY", 1, 1, 1, 2, 50.0))
    tx("rectangle", rect)

    def hole():
        sk.addGeometry(Part.Circle(V(40, 25, 0), V(0, 0, 1), 5))
        sk.renameConstraint(sk.addConstraint(Sketcher.Constraint("DistanceX", 0, 1, 4, 3, 40.0)), "HoleX")
        sk.addConstraint(Sketcher.Constraint("DistanceY", 0, 1, 4, 3, 25.0))
        sk.addConstraint(Sketcher.Constraint("Radius", 4, 5.0))
    tx("hole", hole)

    # With nothing chosen the dock shows the brain's inferred intent.
    shown = pump(4.0, until=lambda: "Inferred" in hud.diagnostics._headline.text())
    shot(hud, "inferred")
    log("inferred intent shown", shown=shown, headline=hud.diagnostics._headline.text()[:120])

    # Choose an intent from the dock, exactly as a learner would: it applies immediately.
    hud.diagnostics._relation.setCurrentIndex(1)
    t0 = time.monotonic()
    drawn = pump(6.0, until=lambda: hud._drawn_finding is not None and hud.scene._root is not None)
    shot(hud, "hint")
    log("hint drawn", drawn=drawn, seconds=round(time.monotonic() - t0, 3),
        dock_text=hud.hint._text.text()[:200], dismiss_enabled=hud.hint._dismiss.isVisible())

    tx("fix with expression", lambda: sk.setExpression("Constraints.HoleX", ".Constraints.Width / 2"))
    cleared = pump(4.0, until=lambda: hud._drawn_finding is None and hud.scene._root is None)
    log("fixed -> cleared", cleared=cleared)

    doc.undo()
    doc.recompute()
    back = pump(5.0, until=lambda: hud._drawn_finding is not None)
    log("undo -> hint back", drawn=back)

    hud.hint._dismiss.click()
    dismissed = pump(4.0, until=lambda: hud._drawn_finding is None)
    log("dismissed", cleared=dismissed)

    # Guide chat: ask in the dock; the runner then jumps to step 2 the way the dashboard does.
    hud.panel._input.setText("make a plate with a centred hole")
    hud.panel._submit()
    planned = pump(6.0, until=lambda: hud.panel._step.isVisible())
    log("guide plan shown", shown=planned, at=hud.panel._step_head.text())
    synced = pump(8.0, until=lambda: hud.panel._step_head.text().startswith("Step 2"))
    shot(hud, "guide")
    log("dashboard jump mirrored", synced=synced, at=hud.panel._step_head.text())
    hud.panel._next.click()
    finished = pump(4.0, until=lambda: not hud.panel._step.isVisible())
    log("finished from dock", finished=finished)

    Gui.ActiveDocument.resetEdit()
    pump(1.0)
    log("left edit", in_edit=bool(Gui.ActiveDocument.getInEdit()))
    cangi_freecad.stop()
    FreeCAD.closeDocument(doc.Name)
    FreeCAD.closeDocument(existing.Name)
    report["ok"] = all([connected, shown, drawn, cleared, back, dismissed, planned, synced, finished])


try:
    main()
except Exception:
    report["error"] = traceback.format_exc()
finally:
    with open(os.environ["APEX_SMOKE_REPORT"], "w") as f:
        json.dump(report, f, indent=1)
    import FreeCAD
    import FreeCADGui
    # Never leave a modified document behind: closing the window would ask "Save changes?".
    try:
        if FreeCADGui.ActiveDocument and FreeCADGui.ActiveDocument.getInEdit():
            FreeCADGui.ActiveDocument.resetEdit()
    except Exception:
        pass
    for name in list(FreeCAD.listDocuments()):
        try:
            FreeCAD.closeDocument(name)
        except Exception:
            pass
    FreeCADGui.getMainWindow().close()
