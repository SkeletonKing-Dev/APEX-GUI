import pytest

from apex.brain.graph import ConstraintGraph
from apex.brain.sketches import rect_with_hole


def analyse(**kw):
    g = ConstraintGraph(rect_with_hole(**kw))
    rect = g.rectangles()[0]
    return g, rect


def test_finds_rectangle_edges_and_hole():
    g, rect = analyse()
    assert (rect.left, rect.right, rect.bottom, rect.top) == ("g3", "g1", "g0", "g2")
    assert rect.width == 80 and rect.corners_constrained == 4 and rect.orientation_constrained == 4
    assert [h.key for h in g.holes(rect)] == ["g4"]


def test_width_parameter_is_the_width_dimension():
    g, rect = analyse()
    params = g.width_parameters(rect)
    assert params[0].constraint == "c9" and params[0].form == "edge_points" and params[0].editable


@pytest.mark.parametrize("mode, reference, depends", [
    ("fixed_left", "left_edge", False),
    ("fixed_origin", "origin", False),
    ("fixed_right", "right_edge", False),
    ("expression_half", "left_edge", True),
    ("symmetric", "midpoint", False),
])
def test_hole_x_drivers(mode, reference, depends):
    g, rect = analyse(hole_mode=mode)
    width = g.width_parameters(rect)[0]
    drivers = [d for d in g.drivers("g4", rect, width) if d.axis in ("x", "xy")]
    assert len(drivers) == 1
    assert drivers[0].reference == reference and drivers[0].depends_on_width is depends


def test_free_hole_has_no_x_driver():
    g, rect = analyse(hole_mode="free")
    assert [d.axis for d in g.drivers("g4", rect)] == ["y", "size"]


def test_no_rectangle_when_a_corner_is_open():
    snap = rect_with_hole()
    snap.geometry[1].params["start"] = [80.0, 5.0]
    assert ConstraintGraph(snap).rectangles() == []


def test_graph_view_lists_dependencies():
    view = ConstraintGraph(rect_with_hole(hole_mode="expression_half")).to_dict()
    assert {"source": "c11", "target": "c9", "role": "depends_on", "order": 0} in view["edges"]
    assert any(n["id"] == "origin" for n in view["nodes"])
    assert view["holes"][0]["key"] == "g4"
