from apex.guide.shape import centroid, closed_loop, describe, describe_constraints


def line(a, b, construction=False):
    e = {"kind": "line", "start": list(a), "end": list(b)}
    if construction:
        e["construction"] = True
    return e


TRIANGLE = [line((0, 0), (60, 0)), line((60, 0), (30, 40)), line((30, 40), (0, 0))]


def test_triangle_with_a_corner_at_the_origin():
    text = describe(TRIANGLE)
    assert text[0] == "outline: closed triangle, corners (0, 0), (60, 0), (30, 40)"
    assert text[1] == ("centre of the outline (centroid): (30, 13.33); the sketch origin (0, 0) is a corner "
                       "of the outline")
    assert text[2] == "extent: x 0 to 60, y 0 to 40 mm (middle of that box (30, 20))"


def test_lines_in_any_order_and_direction_still_close():
    shuffled = [line((30, 40), (60, 0)), line((0, 0), (60, 0)), line((0, 0), (30, 40))]
    assert len(closed_loop([(tuple(e["start"]), tuple(e["end"])) for e in shuffled])) == 3


def test_centred_rectangle_with_a_hole_and_construction_geometry():
    shape = [line((-40, -25), (40, -25)), line((40, -25), (40, 25)), line((40, 25), (-40, 25)),
             line((-40, 25), (-40, -25)), {"kind": "circle", "center": [0, 0], "radius": 5},
             line((-40, -25), (40, 25), construction=True)]
    text = describe(shape)
    assert text[0] == "outline: closed rectangle 80 x 50 mm, corners (-40, -25), (40, -25), (40, 25), (-40, 25)"
    assert text[1].endswith("the sketch origin (0, 0) is inside the outline")
    assert "circle: centre (0, 0), radius 5 mm" in text
    assert text[-1] == "1 construction element (not part of the shape)"


def test_origin_on_an_edge_and_outside():
    on_edge = [line((-10, 0), (10, 0)), line((10, 0), (0, 10)), line((0, 10), (-10, 0))]
    assert describe(on_edge)[1].endswith("is on an edge of the outline")
    away = [line((10, 10), (20, 10)), line((20, 10), (15, 20)), line((15, 20), (10, 10))]
    assert describe(away)[1].endswith("is outside the outline")


def test_a_split_edge_still_counts_as_one_side():
    split = TRIANGLE[1:] + [line((0, 0), (30, 0)), line((30, 0), (60, 0))]
    assert describe(split)[0].startswith("outline: closed triangle")


def test_open_lines_and_empty_sketch():
    assert describe([line((0, 0), (10, 0)), line((10, 0), (10, 5))])[0].startswith(
        "2 lines, not a single closed outline: (0, 0) to (10, 0); (10, 0) to (10, 5)")
    assert describe([]) == []


def test_centroid_of_a_square():
    assert centroid([(0, 0), (2, 0), (2, 2), (0, 2)]) == (1.0, 1.0)


PLATE = [line((0, 0), (80, 0)), line((80, 0), (80, 50)), line((80, 50), (0, 50)), line((0, 50), (0, 0)),
         {"kind": "circle", "center": [40, 25], "radius": 5}]


def test_constraints_are_named_as_in_freecad_and_placed_on_the_shape():
    props = {"constraints": 4, "shape": PLATE, "conflicting": [2], "constraint_list": [
        {"i": 0, "type": "DistanceX", "refs": [["g0", "start"], ["g0", "end"]], "value": 80.0, "name": "Width"},
        {"i": 1, "type": "DistanceX", "refs": [["g0", "start"], ["g4", "center"]], "value": 40.0,
         "expression": ".Constraints.Width / 2"},
        {"i": 2, "type": "Symmetric", "refs": [["g0", "start"], ["g1", "end"], ["g4", "center"]]},
        {"i": 3, "type": "Angle", "refs": [["g0", "edge"], ["axis_h", "edge"]], "value": 0.0, "reference": True}]}
    assert describe_constraints(props) == [
        "constraints (as named in the Constraints list):",
        "  Width: Horizontal distance from point (0, 0) to point (80, 0) = 80 mm",
        "  Constraint2: Horizontal distance from point (0, 0) to circle centre (40, 25) = 40 mm, "
        "set by formula =.Constraints.Width / 2",
        "  Constraint3: Symmetric point (0, 0) and point (80, 50) about circle centre (40, 25) (CONFLICTING)",
        "  Constraint4: Angle from line (0, 0)-(80, 0) to the horizontal axis = 0 deg "
        "(reference only, does not drive)"]


def test_constraints_on_unknown_elements_and_long_lists():
    props = {"constraints": 70, "shape": [], "constraint_list": [
        {"i": i, "type": "Coincident", "refs": [["g99", "start"], ["origin", "point"]]} for i in range(65)]}
    lines = describe_constraints(props)
    assert lines[1] == "  Constraint1: Coincident element g99, the origin (0, 0)"
    assert len(lines) == 62 and lines[-1] == "  ... 10 more not listed"
    assert describe_constraints({"constraints": 3}) == []
    joined = {"shape": TRIANGLE, "constraint_list": [{"i": 0, "type": "Coincident", "refs": [["g0", "end"], ["g1", "start"]]}]}
    assert describe_constraints(joined)[1] == "  Constraint1: Coincident at point (60, 0)"
