"""FreeCAD snapshot adapter and watcher, with fake FreeCAD objects."""
from types import SimpleNamespace as NS

from cangi_freecad import snapshot as adapter
from cangi_freecad.watcher import SketchWatcher


class Vec:
    def __init__(self, x, y):
        self.x, self.y, self.z = x, y, 0.0


class LineSegment:
    def __init__(self, a, b):
        self.StartPoint, self.EndPoint, self.Tag = Vec(*a), Vec(*b), "t-line"


class Circle:
    def __init__(self, c, r):
        self.Center, self.Radius, self.Tag = Vec(*c), r, "t-circle"


class Matrix:
    A = tuple(float(i == j) for i in range(4) for j in range(4))


def con(type_, first, fpos=0, second=-2000, spos=0, value=0.0, name=""):
    return NS(Type=type_, First=first, FirstPos=fpos, Second=second, SecondPos=spos,
              Third=-2000, ThirdPos=0, Value=value, Name=name, Driving=True, IsActive=True)


class FakeSketch:
    TypeId = "Sketcher::SketchObject"

    def __init__(self, name="Sketch", doc="Doc"):
        self.Name = self.Label = name
        self.Document = NS(Name=doc)
        self.Geometry = [LineSegment((0, 0), (80, 0)), Circle((40, 25), 5)]
        self.Constraints = [con("DistanceX", 0, 1, 0, 2, 80.0, "Width"),
                            con("DistanceX", 0, 1, 1, 3, 40.0),
                            con("Coincident", 0, 1, -1, 1),
                            con("PointOnObject", 1, 3, -2, 0),
                            con("InternalAlignment", 1, 0, 0, 0)]
        self.ExpressionEngine = [(".Constraints[1]", ".Constraints.Width / 2"), ("Placement.Base.x", "1")]
        self.DoF = 3
        self.FullyConstrained = False
        self.ConflictingConstraints = [2]
        self.RedundantConstraints = []
        self.MalformedConstraints = []
        self.ExternalGeo = [LineSegment((0, 0), (1, 0)), LineSegment((0, 0), (0, 1))]

    def getConstruction(self, i):
        return False

    def getGlobalPlacement(self):
        return NS(toMatrix=lambda: Matrix())


def test_geo_ids_and_roles():
    assert adapter.geo_key(3, 3) == ("g3", "center")
    assert adapter.geo_key(-1, 1) == ("origin", "point")
    assert adapter.geo_key(-1, 0) == ("axis_h", "edge")
    assert adapter.geo_key(-2, 0) == ("axis_v", "edge")
    assert adapter.geo_key(-3, 1) == ("ext0", "start")


def test_capture_shape():
    snap = adapter.capture(FakeSketch(), "e1", "Doc", 4, 9, "1.1.3")
    assert snap["schema"] == "apex.sketch/1" and snap["scope"] == {"epoch": "e1", "document": "Doc", "sketch": "Sketch"}
    assert [g["kind"] for g in snap["geometry"]] == ["line", "circle"]
    c0, c1, c2, c3, c4 = snap["constraints"]
    assert c0["refs"] == [{"geometry": "g0", "role": "start"}, {"geometry": "g0", "role": "end"}]
    assert c1["expression"] == ".Constraints.Width / 2"
    assert c2["value"] is None and c2["refs"][1] == {"geometry": "origin", "role": "point"}
    assert c3["refs"][1] == {"geometry": "axis_v", "role": "edge"}
    assert c4["kind"] == "unknown" and c4["native_type"] == "InternalAlignment"
    assert snap["solver"]["conflicting"] == ["c1"]
    assert snap["missing"] == ["expressions:Placement.Base.x"] and not snap["complete"]


def test_capture_validates_against_brain_contract():
    from apex.brain.contracts import SketchSnapshot
    sketch = FakeSketch()
    sketch.ExpressionEngine = sketch.ExpressionEngine[:1]
    sketch.Constraints = sketch.Constraints[:4]
    parsed = SketchSnapshot.from_dict(adapter.capture(sketch, "e1", "Doc", 1, 1, "1.1.3"))
    assert parsed.solver.dof == 3 and parsed.constraints[1].expression


def test_tracker_sends_only_on_change_unless_cause_demands():
    sent = []
    tracker = adapter.SnapshotTracker(sent.append, "1.1.3", epoch_prefix="p")
    sk = FakeSketch()
    assert tracker.observe(sk, "Doc")["revision"] == 1
    assert tracker.observe(sk, "Doc") is None
    assert tracker.observe(sk, "Doc", cause="undo")["revision"] == 2
    sk.Constraints[0].Value = 90.0
    assert tracker.observe(sk, "Doc")["revision"] == 3
    assert [m["op"] for m in sent] == ["snapshot"] * 3


def test_tracker_epoch_changes_on_reconnect_and_resends():
    sent = []
    tracker = adapter.SnapshotTracker(sent.append, "1.1.3", epoch_prefix="p")
    sk = FakeSketch()
    tracker.observe(sk, "Doc")
    tracker.reconnected()
    snap = tracker.observe(sk, "Doc")
    assert snap["scope"]["epoch"] == "p.1" and snap["revision"] == 2


class Harness:
    def __init__(self):
        self.sent, self.timers = [], []
        self.sketch = FakeSketch()
        self.pending = False
        self.edit = ("Doc", "Sketch")
        self.tracker = adapter.SnapshotTracker(self.sent.append, "1.1.3", epoch_prefix="p")
        self.watcher = SketchWatcher(
            self.tracker, schedule=lambda ms, fn: self.timers.append(fn),
            resolve=lambda d, n: self.sketch if (d, n) == ("Doc", "Sketch") else None,
            pending_transaction=lambda d: self.pending, sketches_of=lambda d: [self.sketch],
            in_edit=lambda: self.edit)

    def run_timers(self):
        while self.timers:
            self.timers.pop(0)()

    def snaps(self):
        return [m["snapshot"] for m in self.sent if m["op"] == "snapshot"]


def test_watcher_debounces_into_one_snapshot():
    h = Harness()
    for _ in range(5):
        h.watcher.mark(h.sketch)
    assert len(h.timers) == 1
    h.run_timers()
    assert len(h.snaps()) == 1


def test_watcher_waits_for_pending_transaction():
    h = Harness()
    h.pending = True
    h.watcher.mark(h.sketch)
    h.timers.pop(0)()
    assert h.snaps() == [] and len(h.timers) == 1
    h.pending = False
    h.run_timers()
    assert len(h.snaps()) == 1


def test_watcher_keeps_the_stronger_cause():
    h = Harness()
    h.watcher.mark(h.sketch, "undo")
    h.watcher.mark(h.sketch, "commit")
    h.run_timers()
    assert h.snaps()[0]["cause"] == "undo"


def test_focus_messages_are_deduplicated_and_cleared():
    h = Harness()
    h.watcher.edit_changed(h.sketch, True)
    h.watcher.activated(NS(Name="Doc"))
    h.edit = None
    h.watcher.edit_changed(h.sketch, False)
    focus = [m["scope"] for m in h.sent if m["op"] == "focus"]
    assert focus == [{"epoch": "p.0", "document": "Doc", "sketch": "Sketch"},
                     {"epoch": "p.0", "document": None, "sketch": None}]


def test_check_request_captures_immediately():
    h = Harness()
    assert h.watcher.request_check()
    assert h.snaps()[0]["cause"] == "check"
    h.edit = None
    assert not h.watcher.request_check()


def test_closing_a_document_drops_pending_work_and_reports_scope():
    h = Harness()
    h.watcher.mark(h.sketch)
    h.watcher.closed("Doc")
    h.run_timers()
    assert h.snaps() == []
    assert any(m["op"] == "scope_closed" for m in h.sent)
