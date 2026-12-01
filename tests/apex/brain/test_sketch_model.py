import pytest

from apex.brain.contracts import Constraint, Ref
from apex.brain.sketch import expressions
from apex.brain.sketch.model import SketchModel, UnsupportedSketch
from apex.brain.sketches import rect_with_hole

NAMES = {"Width": 80.0, "#9": 80.0, "Height": 50.0}


@pytest.mark.parametrize("text, value", [
    (".Constraints.Width / 2", 40.0),
    ("Constraints.Width/2", 40.0),
    ("Sketch.Constraints.Width * 0.5", 40.0),
    ("Constraints[9] / 2", 40.0),
    ("(Constraints.Width - 10 mm) / 2", 35.0),
    ("-Constraints.Height + 2 cm", -30.0),
    ("1.5e1", 15.0),
])
def test_expressions(text, value):
    assert expressions.evaluate(text, NAMES.__getitem__) == pytest.approx(value)


@pytest.mark.parametrize("text", ["Spreadsheet.Width", "Constraints.Width +", "max(1, 2)", "mm", "1/0"])
def test_unsupported_expressions_raise(text):
    with pytest.raises(expressions.ExpressionError):
        expressions.evaluate(text, NAMES.__getitem__)


def test_expression_references():
    assert expressions.references(".Constraints.Width / 2 + Constraints[3]") == {"Width", "#3"}


def x_of(model, x, key="g4"):
    return x[model.var(key, "cx")]


def test_baseline_is_feasible_and_fully_constrained():
    model = SketchModel(rect_with_hole())
    model.check()
    assert model.solve().converged
    assert model.dof() == 0


def test_free_hole_has_one_dof_in_x():
    snap = rect_with_hole(hole_mode="free")
    model = SketchModel(snap)
    assert model.dof() == 1
    cx = model.var("g4", "cx")
    assert not model.is_determined(model.x0, cx)
    assert model.is_determined(model.x0, model.var("g4", "cy"))


@pytest.mark.parametrize("mode, expected_x", [
    ("fixed_left", 40.0), ("fixed_origin", 40.0), ("fixed_right", 60.0),
    ("expression_half", 50.0), ("symmetric", 50.0)])
def test_width_edit_moves_hole_as_constrained(mode, expected_x):
    model = SketchModel(rect_with_hole(hole_mode=mode), overrides={"c9": 100.0})
    result = model.solve()
    assert result.converged
    assert x_of(model, result.x) == pytest.approx(expected_x, abs=1e-6)
    assert result.x[model.var("g1", "x1")] == pytest.approx(100.0, abs=1e-6)


def test_free_hole_stays_close_to_where_it_was():
    model = SketchModel(rect_with_hole(hole_mode="free"), overrides={"c9": 100.0})
    result = model.solve()
    assert result.converged
    assert x_of(model, result.x) == pytest.approx(40.0, abs=1e-6)


def test_pin_builds_a_feasible_witness_for_a_free_coordinate():
    model = SketchModel(rect_with_hole(hole_mode="free"), overrides={"c9": 100.0})
    cx = model.var("g4", "cx")
    result = model.solve(pins=[(cx, 75.0)])
    assert result.converged and result.x[cx] == pytest.approx(75.0)


def test_pin_cannot_move_a_determined_coordinate():
    model = SketchModel(rect_with_hole(hole_mode="fixed_left"), overrides={"c9": 100.0})
    cx = model.var("g4", "cx")
    result = model.solve(pins=[(cx, 75.0)])
    assert not result.converged


def test_unsupported_constraint_is_reported_not_guessed():
    snap = rect_with_hole()
    snap.constraints.append(Constraint("c99", "tangent", "Tangent", [Ref("g4", "edge"), Ref("g0", "edge")]))
    model = SketchModel(snap)
    with pytest.raises(UnsupportedSketch, match="Tangent"):
        model.check()


def test_reference_dimensions_do_not_drive():
    snap = rect_with_hole(hole_mode="free")
    snap.constraints.append(Constraint("c99", "distance_x", "DistanceX",
                                       [Ref("g0", "start"), Ref("g4", "center")], 40.0, "mm", driving=False))
    assert SketchModel(snap).dof() == 1


def test_circular_expression_is_unsupported():
    snap = rect_with_hole(hole_mode="expression_half")
    snap.constraints[9].expression = ".Constraints.HoleX * 2"
    with pytest.raises(UnsupportedSketch, match="circular"):
        SketchModel(snap)


def test_geometry_at_reports_solved_geometry():
    model = SketchModel(rect_with_hole(hole_mode="expression_half"), overrides={"c9": 100.0})
    geo = {g.key: g for g in model.geometry_at(model.solve().x)}
    assert geo["g4"].params["center"][0] == pytest.approx(50.0)
    assert geo["g0"].params["end"][0] == pytest.approx(100.0)
