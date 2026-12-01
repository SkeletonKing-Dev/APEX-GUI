"""Runs inside a detached `freecadcmd` process. Never touches a user's live document.

Input: a JSON job file named by APEX_JOB. Output: a JSON result file named by APEX_RESULT.
APEX_PLUGIN_PATH points at plugins/freecad/Cangi so the plugin's own snapshot adapter is used
for every capture (the same code path as the live plugin).

Jobs:
  {"job": "capture", "snapshots": [snapshot, ...]}
      Rebuild each snapshot as a FreeCAD sketch, recompute, and capture it back.
  {"job": "probe", "snapshot": snapshot, "edit": {"constraint": "c9", "value": 100.0},
   "pin": {"geometry": "g4", "axis": "x", "value": 75.0} | null}
      Rebuild, apply the datum edit, recompute, capture. With a pin, also add a temporary
      DistanceX/DistanceY on the target point and report whether FreeCAD still solves.

Only the standard library and FreeCAD modules are imported here (FreeCAD ships its own Python).
"""
import json
import os
import sys
import time
import traceback

ROLE_POS = {"edge": 0, "start": 1, "end": 2, "center": 3, "point": 1}
NATIVE = {"coincident": "Coincident", "horizontal": "Horizontal", "vertical": "Vertical",
          "distance_x": "DistanceX", "distance_y": "DistanceY", "distance": "Distance",
          "radius": "Radius", "diameter": "Diameter", "point_on_object": "PointOnObject",
          "symmetric": "Symmetric", "equal": "Equal", "parallel": "Parallel",
          "perpendicular": "Perpendicular", "block": "Block", "angle": "Angle", "tangent": "Tangent"}
DIMENSIONAL = ("distance_x", "distance_y", "distance", "radius", "diameter", "angle")


class Unsupported(Exception):
    pass


def geo_id(ref):
    g = ref["geometry"]
    if g == "origin":
        return -1, 1
    if g == "axis_h":
        return -1, 0
    if g == "axis_v":
        return -2, 0
    if g.startswith("g"):
        return int(g[1:]), ROLE_POS[ref["role"]]
    raise Unsupported("cannot rebuild reference to %s" % g)


def build_sketch(doc, snap, name="Sketch"):
    import FreeCAD
    import Part
    import Sketcher
    V = FreeCAD.Vector
    sketch = doc.addObject("Sketcher::SketchObject", name)
    for g in snap["geometry"]:
        if g["key"].startswith("ext"):
            raise Unsupported("external geometry cannot be rebuilt in a detached sketch")
        p = g["params"]
        if g["kind"] == "line":
            geo = Part.LineSegment(V(*p["start"], 0), V(*p["end"], 0))
        elif g["kind"] == "circle":
            geo = Part.Circle(V(*p["center"], 0), V(0, 0, 1), p["radius"])
        elif g["kind"] == "arc":
            geo = Part.ArcOfCircle(Part.Circle(V(*p["center"], 0), V(0, 0, 1), p["radius"]),
                                   p["start_angle"], p["end_angle"])
        elif g["kind"] == "point":
            geo = Part.Point(V(*p["at"], 0))
        else:
            raise Unsupported("geometry kind %s" % g["kind"])
        index = sketch.addGeometry(geo, bool(g.get("construction")))
        if "g%d" % index != g["key"]:
            raise Unsupported("geometry keys must be g0..gN in order")
    for c in snap["constraints"]:
        native = NATIVE.get(c["kind"])
        if native is None:
            raise Unsupported("constraint %s (%s)" % (c["key"], c.get("native_type")))
        args = []
        for ref in c["refs"]:
            gid, pos = geo_id(ref)
            args.append(gid)
            if ref["role"] != "edge":
                args.append(pos)
        if c["kind"] in DIMENSIONAL:
            args.append(float(c["value"]))
        index = sketch.addConstraint(Sketcher.Constraint(native, *args))
        if "c%d" % index != c["key"]:
            raise Unsupported("constraint keys must be c0..cN in order")
        if c.get("name"):
            sketch.renameConstraint(index, c["name"])
        if not c.get("driving", True):
            sketch.setDriving(index, False)
        if not c.get("active", True):
            sketch.setActive(index, False)
    for c in snap["constraints"]:
        if c.get("expression"):
            sketch.setExpression("Constraints[%d]" % int(c["key"][1:]), c["expression"])
    doc.recompute()
    return sketch


def capture(sketch, doc_key, revision=1):
    import FreeCAD
    from cangi_freecad.snapshot import capture as plugin_capture
    return plugin_capture(sketch, "detached", doc_key, revision, revision,
                          ".".join(FreeCAD.Version()[:3]), "committed", "check")


def run_capture(job):
    import FreeCAD
    out = []
    for i, snap in enumerate(job["snapshots"]):
        doc = FreeCAD.newDocument("ApexCapture%d" % i)
        try:
            sketch = build_sketch(doc, snap, snap.get("scope", {}).get("sketch", "Sketch"))
            out.append({"ok": True, "snapshot": capture(sketch, doc.Name)})
        except Unsupported as exc:
            out.append({"ok": False, "reason": "unsupported: %s" % exc})
        finally:
            FreeCAD.closeDocument(doc.Name)
    return {"captures": out}


def run_probe(job):
    import FreeCAD
    import Sketcher
    snap = job["snapshot"]
    doc = FreeCAD.newDocument("ApexProbe")
    t0 = time.perf_counter()
    try:
        try:
            sketch = build_sketch(doc, snap)
        except Unsupported as exc:
            return {"ok": False, "reason": "unsupported: %s" % exc}
        baseline = capture(sketch, doc.Name, 1)
        edit = job["edit"]
        index = int(edit["constraint"][1:])
        sketch.setDatum(index, FreeCAD.Units.Quantity("%r mm" % float(edit["value"])))
        doc.recompute()
        edited = capture(sketch, doc.Name, 2)
        result = {"ok": True, "baseline": baseline, "edited": edited,
                  "solve_status": int(sketch.solve()), "witness": None,
                  "edit_elapsed_s": time.perf_counter() - t0}
        pin = job.get("pin")
        if pin:
            gid = int(pin["geometry"][1:])
            kind = "DistanceX" if pin["axis"] == "x" else "DistanceY"
            added = sketch.addConstraint(Sketcher.Constraint(kind, gid, 3, float(pin["value"])))
            doc.recompute()
            status = int(sketch.solve())
            witness = capture(sketch, doc.Name, 3)
            sketch.delConstraint(added)
            result["witness"] = {"solve_status": status, "snapshot": witness}
        return result
    finally:
        FreeCAD.closeDocument(doc.Name)


def run_trace(job):
    """Scripted editing session through the plugin's real observer, watcher and tracker.

    Covers: incremental construction in transactions, a width resize, undo, redo, a second
    document with a same-named sketch, and leaving edit mode.
    """
    import FreeCAD
    import Part
    import Sketcher
    from cangi_freecad.observers import DocObserver
    from cangi_freecad.snapshot import SnapshotTracker
    from cangi_freecad.watcher import SketchWatcher
    V = FreeCAD.Vector
    messages, queue, editing, log = [], [], [None], []
    tracker = SnapshotTracker(messages.append, ".".join(FreeCAD.Version()[:3]), epoch_prefix="trace")

    def resolve(d, n):
        try:
            return FreeCAD.getDocument(d).getObject(n)
        except Exception:
            return None

    watcher = SketchWatcher(
        tracker, schedule=lambda ms, fn: queue.append(fn), resolve=resolve,
        pending_transaction=lambda d: bool(getattr(FreeCAD.getDocument(d), "HasPendingTransaction", False)),
        sketches_of=lambda d: [o for o in FreeCAD.getDocument(d).Objects if o.TypeId == "Sketcher::SketchObject"],
        in_edit=lambda: editing[0])
    observer = DocObserver(lambda *a, **k: None, watcher=watcher)
    FreeCAD.addDocumentObserver(observer)

    def settle(label):
        while queue:
            queue.pop(0)()
        log.append({"step": label, "messages": len(messages)})

    def step(doc, label, fn):
        doc.openTransaction(label)
        fn()
        doc.commitTransaction()
        doc.recompute()
        settle(label)

    try:
        docs = []
        for doc_name, hole_mode in (("PartA", "fixed_left"), ("PartB", "expression_half")):
            doc = FreeCAD.newDocument(doc_name)
            doc.UndoMode = 1
            docs.append(doc)
            sk = doc.addObject("Sketcher::SketchObject", "Sketch")
            doc.recompute()
            editing[0] = (doc.Name, sk.Name)
            watcher.edit_changed(sk, True)
            settle("edit_enter %s" % doc.Name)
            pts = [V(0, 0, 0), V(80, 0, 0), V(80, 50, 0), V(0, 50, 0)]

            def rectangle():
                for i in range(4):
                    sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
                for i in range(4):
                    sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
                for i, t in ((0, "Horizontal"), (2, "Horizontal"), (1, "Vertical"), (3, "Vertical")):
                    sk.addConstraint(Sketcher.Constraint(t, i))
            step(doc, "rectangle", rectangle)

            def dimensions():
                sk.addConstraint(Sketcher.Constraint("Coincident", 0, 1, -1, 1))
                w = sk.addConstraint(Sketcher.Constraint("DistanceX", 0, 1, 0, 2, 80.0))
                sk.renameConstraint(w, "Width")
                h = sk.addConstraint(Sketcher.Constraint("DistanceY", 1, 1, 1, 2, 50.0))
                sk.renameConstraint(h, "Height")
            step(doc, "dimensions", dimensions)
            step(doc, "hole", lambda: sk.addGeometry(Part.Circle(V(40, 25, 0), V(0, 0, 1), 5)))

            def place_hole():
                x = sk.addConstraint(Sketcher.Constraint("DistanceX", 0, 1, 4, 3, 40.0))
                sk.renameConstraint(x, "HoleX")
                sk.addConstraint(Sketcher.Constraint("DistanceY", 0, 1, 4, 3, 25.0))
                sk.addConstraint(Sketcher.Constraint("Radius", 4, 5.0))
                if hole_mode == "expression_half":
                    sk.setExpression("Constraints.HoleX", ".Constraints.Width / 2")
            step(doc, "place hole", place_hole)
            if doc_name == "PartA":
                step(doc, "resize", lambda: sk.setDatum("Width", FreeCAD.Units.Quantity("100 mm")))
                doc.undo()
                doc.recompute()
                settle("undo")
                doc.redo()
                doc.recompute()
                settle("redo")
                doc.undo()
                doc.recompute()
                settle("undo again")
        FreeCAD.setActiveDocument("PartA")
        editing[0] = ("PartA", "Sketch")
        watcher.activated(docs[0])
        settle("switch back to PartA")
        editing[0] = None
        watcher.edit_changed(docs[0].getObject("Sketch"), False)
        settle("edit_exit")
    finally:
        FreeCAD.removeDocumentObserver(observer)
        for doc in FreeCAD.listDocuments().values():
            FreeCAD.closeDocument(doc.Name)
    return {"ok": True, "messages": messages, "log": log}


def main():
    plugin = os.environ.get("APEX_PLUGIN_PATH")
    if plugin and plugin not in sys.path:
        sys.path.insert(0, plugin)
    with open(os.environ["APEX_JOB"]) as f:
        job = json.load(f)
    try:
        import FreeCAD
        version = ".".join(FreeCAD.Version()[:3])
        if job["job"] == "capture":
            result = run_capture(job)
        elif job["job"] == "probe":
            result = run_probe(job)
        elif job["job"] == "trace":
            result = run_trace(job)
        else:
            result = {"ok": False, "reason": "unknown job %r" % job["job"]}
        result["host_version"] = version
    except Exception:
        result = {"ok": False, "reason": "worker crashed", "traceback": traceback.format_exc()}
    with open(os.environ["APEX_RESULT"], "w") as f:
        json.dump(result, f)


if os.environ.get("APEX_JOB") and os.environ.get("APEX_RESULT"):
    main()
