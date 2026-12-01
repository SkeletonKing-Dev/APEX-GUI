"""Rule, probe, explanation and the demo fixture gate."""
import pytest

from apex.brain import explain
from apex.brain.check import check_snapshot, run_fixtures
from apex.brain.contracts import Constraint, Ref, Scope
from apex.brain.fixtures import BY_ID, DEMO_FIXTURES
from apex.brain.intent.declared import TaskDeclaration
from apex.brain.probe import analytic
from apex.brain.records import CENTERED, FIXED_LEFT, FIXED_RIGHT, Relationship
from apex.brain.rules import hole_position as rule
from apex.brain.sketches import rect_with_hole


def probe(mode, rel, **kw):
    snap = rect_with_hole(hole_mode=mode, **kw)
    ctx = rule.analyse(snap)
    req = rule.plan_probe(ctx, ctx.holes[0], rel, TaskDeclaration(rel.relation, distance_mm=rel.distance_mm,
                                                                    trial_width_mm=100.0))
    return analytic.evaluate(req, snap, ctx.rectangle.left, ctx.rectangle.right)


@pytest.mark.parametrize("fixture", DEMO_FIXTURES, ids=lambda f: f.id)
def test_demo_fixture_gate(fixture):
    row = [r for r in run_fixtures() if r["fixture"]["id"] == fixture.id][0]
    assert row["outcome"] == fixture.expected_outcome
    assert row["auto"]["action"] == fixture.expected_auto
    assert row["on_request"]["action"] == fixture.expected_on_request


def test_identifiability_pair_has_identical_observations():
    a, b = BY_ID["genuine_defect"].snapshot(), BY_ID["valid_alternative"].snapshot()
    strip = lambda s: ([g.to_dict() for g in s.geometry], [c.to_dict() for c in s.constraints])
    assert strip(a) == strip(b)


CENTRED = Relationship(CENTERED, "g4")
LEFT40 = Relationship(FIXED_LEFT, "g4", 40.0)
RIGHT40 = Relationship(FIXED_RIGHT, "g4", 40.0)


@pytest.mark.parametrize("mode, rel, outcome, x_after", [
    ("fixed_left", CENTRED, "violated", 40.0),
    ("fixed_left", LEFT40, "preserved", 40.0),
    ("fixed_origin", LEFT40, "preserved", 40.0),
    ("fixed_right", CENTRED, "violated", 60.0),
    ("fixed_right", RIGHT40, "preserved", 60.0),
    ("expression_half", CENTRED, "preserved", 50.0),
    ("expression_half", LEFT40, "violated", 50.0),
    ("symmetric", CENTRED, "preserved", 50.0),
    ("free", CENTRED, "possible_violation", 40.0),
    ("free", LEFT40, "possible_violation", 40.0),
])
def test_probe_outcomes(mode, rel, outcome, x_after):
    res = probe(mode, rel)
    assert res.outcome == outcome, res.reason
    assert res.after["x_center"] == pytest.approx(x_after, abs=1e-6)
    assert res.before["width"] == pytest.approx(80.0) and res.after["width"] == pytest.approx(100.0)


def test_free_witness_is_feasible_and_off_target():
    res = probe("free", LEFT40)
    w = res.witness["measure"]
    assert res.witness["kind"] == "alternate_feasible"
    assert abs(w["deviation_mm"]) > 1.0 and w["width"] == pytest.approx(100.0)


def test_shrinking_also_works():
    snap = rect_with_hole(hole_mode="fixed_left")
    ctx = rule.analyse(snap)
    req = rule.plan_probe(ctx, ctx.holes[0], CENTRED, TaskDeclaration(CENTERED, trial_width_mm=60.0))
    res = analytic.evaluate(req, snap, "g3", "g1")
    assert res.outcome == "violated" and res.after["midpoint"] == pytest.approx(30.0)


def test_infeasible_edit_is_inconclusive():
    snap = rect_with_hole(hole_mode="fixed_left")
    ctx = rule.analyse(snap)
    req = rule.plan_probe(ctx, ctx.holes[0], CENTRED, TaskDeclaration(CENTERED, trial_width_mm=30.0))
    req.edit["to"] = 30.0
    res = analytic.evaluate(req, snap, "g3", "g1")
    assert res.outcome in ("inconclusive", "violated")
    # The hole at 40 mm cannot fit inside a 30 mm plate, but the sketch itself still solves; the
    # rule reports what the solver does rather than guessing.


def test_stale_request_is_rejected():
    snap = rect_with_hole()
    ctx = rule.analyse(snap)
    req = rule.plan_probe(ctx, ctx.holes[0], CENTRED, None)
    newer = rect_with_hole(revision=2)
    assert analytic.evaluate(req, newer, "g3", "g1").reason.startswith("stale")


@pytest.mark.parametrize("mutate, reason", [
    (lambda s: s.capabilities.remove("constraints"), "adapter cannot supply"),
    (lambda s: setattr(s, "phase", "editing"), "still being edited"),
    (lambda s: (setattr(s, "complete", False), s.missing.append("expressions:Foo")), "incomplete"),
    (lambda s: s.solver.conflicting.append("c1"), "conflicting"),
    (lambda s: s.geometry.pop(4), "no hole"),
    (lambda s: [c.__setattr__("driving", False) for c in s.constraints if c.name == "Width"], "width"),
])
def test_rule_preconditions_report_unsupported_input(mutate, reason):
    snap = rect_with_hole()
    if "no hole" in reason:
        snap.constraints = [c for c in snap.constraints if all(r.geometry != "g4" for r in c.refs)]
    mutate(snap)
    ctx = rule.analyse(snap)
    assert not ctx.applicable and reason in "; ".join(ctx.unsupported)


def test_unsupported_constraint_makes_the_probe_inconclusive():
    snap = rect_with_hole()
    snap.constraints.append(Constraint("c99", "tangent", "Tangent", [Ref("g4", "edge"), Ref("g0", "edge")]))
    report = check_snapshot(snap, TaskDeclaration(CENTERED))
    res = report["diagnosis"]["evaluations"][0]["result"]
    assert res["outcome"] == "inconclusive" and "Tangent" in res["reason"]
    assert report["decision"]["action"] == "silent"


def test_named_width_constraint_must_exist():
    report = check_snapshot(rect_with_hole(), TaskDeclaration(CENTERED, width_constraint="Breadth"))
    assert "named Breadth" in report["decision"]["reason"]


def test_two_holes_are_independent_targets():
    snap = rect_with_hole(hole_mode="fixed_left")
    from apex.brain.contracts import Geometry
    snap.geometry.append(Geometry("g5", "circle", {"center": [60.0, 25.0], "radius": 4.0}))
    snap.constraints += [
        Constraint("c14", "distance_x", "DistanceX", [Ref("g0", "start"), Ref("g5", "center")], 60.0, "mm"),
        Constraint("c15", "distance_y", "DistanceY", [Ref("g0", "start"), Ref("g5", "center")], 25.0, "mm"),
        Constraint("c16", "radius", "Radius", [Ref("g5", "edge")], 4.0, "mm")]
    decl = TaskDeclaration(FIXED_LEFT, target="g5", distance_mm=60.0)
    report = check_snapshot(snap, decl)
    by_target = {e["target"]: e for e in report["diagnosis"]["evaluations"]}
    assert by_target["g5"]["result"]["outcome"] == "preserved"
    assert by_target["g4"]["status"] == "no_intent"


@pytest.mark.parametrize("level", explain.LEVELS)
def test_hint_levels(level):
    res = probe("fixed_left", CENTRED)
    h = explain.hint(CENTRED, res, level)
    assert h["level"] == level and h["text"]
    if level == "instructional":
        assert h["text"].startswith("If you increase the width from 80 to 100 mm, the hole stays 40 mm "
                                    "from the left edge. The new midpoint is 50 mm from the left edge.")


def test_possible_violation_is_worded_can_move():
    h = explain.hint(CENTRED, probe("free", CENTRED))
    assert h["wording"] == "can move" and "can move" in h["text"]


def test_fixture_scope_is_per_fixture():
    assert BY_ID["genuine_defect"].snapshot().scope == Scope("sim", "Fixture", "genuine_defect")
