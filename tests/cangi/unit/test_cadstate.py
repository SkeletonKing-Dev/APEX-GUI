"""FreeCAD CAD-state reader and publisher, with fake FreeCAD objects."""
from types import SimpleNamespace as NS

from cangi_freecad.cadstate import StatePublisher, describe_document, describe_object


class Quantity:
    def __init__(self, value, text):
        self.Value, self.Unit, self.UserString = value, "mm", text


class Vec:
    def __init__(self, x, y):
        self.x, self.y, self.z = x, y, 0.0


class LineSegment:
    def __init__(self, a, b):
        self.StartPoint, self.EndPoint = Vec(*a), Vec(*b)


class Obj:
    def __init__(self, name, type_id, parent=None, state=("Up-to-date",), in_list=(), **props):
        self.Name, self.Label, self.TypeId = name, props.pop("Label", name), type_id
        self.State, self.InList, self._parent = list(state), list(in_list), parent
        self.__dict__.update(props)

    def getParentGeoFeatureGroup(self):
        return self._parent


def model():
    body = Obj("Body", "PartDesign::Body")
    origin = Obj("Origin", "App::Origin", body)
    plane = Obj("XY_Plane", "App::Plane", body, in_list=[origin])
    triangle = [LineSegment((0, 0), (60, 0)), LineSegment((60, 0), (30, 40)), LineSegment((30, 40), (0, 0)),
                LineSegment((0, 0), (30.00001, 40))]
    sketch = Obj("Sketch", "Sketcher::SketchObject", body, Geometry=triangle, DoF=4, FullyConstrained=False,
                 Constraints=[NS(Name="Width", Type="DistanceX", Value=80.0, First=0, FirstPos=1, Second=0,
                                 SecondPos=2, Third=-2000, ThirdPos=0),
                              NS(Name="", Type="Coincident", Value=0.0, First=0, FirstPos=2, Second=1,
                                 SecondPos=1, Third=-2000, ThirdPos=0, Driving=True, IsActive=True)],
                 ExpressionEngine=[(".Constraints.Width", "Spreadsheet.W")], ConflictingConstraints=[2],
                 AttachmentSupport=[(plane, ("",))])
    pad = Obj("Pad", "PartDesign::Pad", body, Length=Quantity(10.5, "10.50 mm"),
              Length2=Quantity(10, "10.00 mm"), Offset=Quantity(0, "0.00 mm"), Type="Length",
              Midplane=False, Reversed=False, Profile=(sketch, []))
    pocket = Obj("Pocket", "PartDesign::Pocket", body, state=("Invalid", "Error"), Length=Quantity(5, "5.00 mm"),
                 Type="Length", BaseFeature=pad)
    sketch.getConstruction = lambda i: i == 3
    body.Group, body.Tip = [origin, plane, sketch, pad, pocket], pocket
    box = Obj("Box", "Part::Box", Label="Base plate", Length=Quantity(10, "10.00 mm"), MapMode="Deactivated")
    return NS(Name="Plate", Label="Plate", FileName="", Objects=[body, origin, plane, sketch, pad, pocket, box])


def test_document_lists_model_objects_without_origin_helpers():
    doc = describe_document(model())
    assert [o["name"] for o in doc["objects"]] == ["Body", "Sketch", "Pad", "Pocket", "Box"]
    body = doc["objects"][0]
    assert body["props"] == {"features": ["Sketch", "Pad", "Pocket"], "tip": "Pocket"} and body["parent"] is None


def test_feature_dimensions_are_readable_and_defaults_dropped():
    pad = describe_object(model().Objects[4])
    assert pad["parent"] == "Body"
    assert pad["props"] == {"Length": "10.5 mm", "Type": "Length", "Profile": "Sketch"}
    box = describe_object(model().Objects[6])
    assert box["label"] == "Base plate" and box["props"] == {"Length": "10 mm"}


def test_sketch_summary_and_recompute_errors():
    objs = model().Objects
    props = describe_object(objs[3])["props"]
    shape = props.pop("shape")
    constraints = props.pop("constraint_list")
    assert props == {"geometry": 4, "constraints": 2, "dof": 4, "fully_constrained": False,
                     "named": {"Width": 80.0}, "on": "XY_Plane", "conflicting": [1]}
    assert constraints == [
        {"i": 0, "type": "DistanceX", "refs": [["g0", "start"], ["g0", "end"]], "value": 80.0, "name": "Width",
         "expression": "Spreadsheet.W"},
        {"i": 1, "type": "Coincident", "refs": [["g0", "end"], ["g1", "start"]]}]
    assert shape[0] == {"kind": "line", "start": [0.0, 0.0], "end": [60.0, 0.0]}
    assert shape[3] == {"kind": "line", "start": [0.0, 0.0], "end": [30.0, 40.0], "construction": True}
    assert describe_object(objs[5])["error"] is True and describe_object(objs[4])["error"] is False


def test_long_documents_are_truncated():
    doc = NS(Name="D", Objects=[Obj("B%d" % i, "Part::Box") for i in range(5)])
    out = describe_document(doc, limit=3)
    assert len(out["objects"]) == 3 and out["truncated"]


class Clock:
    def __init__(self):
        self.pending = []

    def schedule(self, ms, fn):
        self.pending.append((ms, fn))

    def run(self):
        pending, self.pending = self.pending, []
        for _, fn in pending:
            fn()


def test_publisher_throttles_changes_and_skips_unchanged_state():
    sent, clock, state = [], Clock(), {"documents": []}
    pub = StatePublisher(sent.append, clock.schedule, read=lambda: dict(state), throttle_ms=600)
    pub.changed()
    pub.changed()
    assert [ms for ms, _ in clock.pending] == [600]
    clock.run()
    assert sent == [{"op": "cad_state", "reason": "change", "state": {"documents": []}}]
    pub.changed()
    clock.run()
    assert len(sent) == 1
    state["workbench"] = "SketcherWorkbench"
    pub.changed()
    clock.run()
    assert len(sent) == 2 and sent[-1]["state"]["workbench"] == "SketcherWorkbench"


def test_publisher_resends_everything_on_reconnect():
    sent, clock = [], Clock()
    pub = StatePublisher(sent.append, clock.schedule, read=lambda: {"documents": []})
    pub.changed()
    clock.run()
    pub.reconnected()
    assert clock.pending[0][0] == 0
    clock.run()
    assert [m["reason"] for m in sent] == ["change", "connect"]


def test_publisher_survives_a_failed_read():
    sent, clock = [], Clock()

    def boom():
        raise RuntimeError("document closing")
    pub = StatePublisher(sent.append, clock.schedule, read=boom)
    pub.changed()
    clock.run()
    pub.changed()
    assert sent == [] and len(clock.pending) == 1


def test_sketch_constraints_cover_origin_angles_and_flags():
    sketch = Obj("S", "Sketcher::SketchObject", Geometry=[], Constraints=[
        NS(Name="", Type="Angle", Value=0.5235987756, First=0, FirstPos=0, Second=-1, SecondPos=0,
           Third=-2000, ThirdPos=0, Driving=False, IsActive=False),
        NS(Name="", Type="DistanceY", Value=5.0, First=-1, FirstPos=1, Second=-3, SecondPos=3,
           Third=-2000, ThirdPos=0)])
    sketch.getConstruction = lambda i: False
    out = describe_object(sketch)["props"]["constraint_list"]
    assert out[0] == {"i": 0, "type": "Angle", "refs": [["g0", "edge"], ["axis_h", "edge"]], "value": 30.0,
                      "reference": True, "inactive": True}
    assert out[1]["refs"] == [["origin", "point"], ["ext0", "center"]]


def test_unreadable_constraints_do_not_break_the_sketch():
    sketch = Obj("S", "Sketcher::SketchObject", Geometry=[], Constraints=[NS(Name="", Value=1.0)],
                 ExpressionEngine=[(".Constraints[x]", "1")])
    props = describe_object(sketch)["props"]
    assert props["constraints"] == 1 and "constraint_list" not in props
