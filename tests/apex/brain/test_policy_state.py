"""Intervention policy lifecycle, declared intent store and the state reducer."""
import json
from pathlib import Path

import pytest

from apex.brain import diagnose
from apex.brain.contracts import Scope, SketchSnapshot
from apex.brain.intent.declared import ALL_HOLES, DeclarationError, IntentStore, TaskDeclaration, declared_belief
from apex.brain.policy import InterventionPolicy, PolicyConfig
from apex.brain.records import CENTERED, FIXED_LEFT, FREE, IntentBelief, Relationship
from apex.brain.sketches import rect_with_hole
from apex.brain.state import StateStore

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "freecad"


def run(snap, decl, belief=None):
    return diagnose.run(snap, lambda t: belief or declared_belief(decl, t), lambda t: decl)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


DEFECT = TaskDeclaration(CENTERED, trial_width_mm=100.0)


def test_warn_then_clear_when_fixed():
    policy = InterventionPolicy()
    d1, f1 = policy.decide(run(rect_with_hole(revision=1), DEFECT))
    assert d1.action == "warn" and f1 is not None
    d2, f2 = policy.decide(run(rect_with_hole(hole_mode="expression_half", revision=2), DEFECT))
    assert d2.action == "clear" and d2.previous_finding_id == f1.id and f2 is None
    assert policy.active(f1.scope) is None


def test_same_finding_on_next_revision_is_refreshed_not_duplicated():
    policy = InterventionPolicy()
    policy.decide(run(rect_with_hole(revision=1), DEFECT))
    d, f = policy.decide(run(rect_with_hole(revision=2), DEFECT))
    assert d.action == "warn" and "unchanged" in d.reason and f.revision == 2


def test_dismissed_finding_stays_quiet_until_consequence_changes():
    policy = InterventionPolicy()
    _, f = policy.decide(run(rect_with_hole(revision=1), DEFECT))
    assert policy.dismiss(f.scope, f.id).action == "clear"
    d, _ = policy.decide(run(rect_with_hole(revision=2), DEFECT))
    assert d.action == "silent"
    d, f2 = policy.decide(run(rect_with_hole(revision=3, hole_x=30.0), DEFECT))
    assert d.action == "warn" and f2.equivalence != f.equivalence


def test_manual_check_shows_a_dismissed_finding_again():
    policy = InterventionPolicy()
    _, f = policy.decide(run(rect_with_hole(revision=1), DEFECT))
    policy.dismiss(f.scope, f.id)
    d, _ = policy.decide(run(rect_with_hole(revision=2), DEFECT), on_request=True)
    assert d.action == "warn"


def test_cooldown_after_a_flapping_fix():
    clock = Clock()
    policy = InterventionPolicy(PolicyConfig(cooldown_s=10), clock)
    policy.decide(run(rect_with_hole(revision=1), DEFECT))
    policy.decide(run(rect_with_hole(hole_mode="expression_half", revision=2), DEFECT))
    clock.t = 5
    assert policy.decide(run(rect_with_hole(revision=3), DEFECT))[0].action == "silent"
    clock.t = 20
    assert policy.decide(run(rect_with_hole(revision=4), DEFECT))[0].action == "warn"


def test_confident_inferred_intent_warns_by_default():
    belief = IntentBelief("g4", "inferred", "resolved", Relationship(CENTERED, "g4"),
                          probabilities={CENTERED: 0.97, FIXED_LEFT: 0.03}, margin=0.94)
    assert InterventionPolicy().decide(run(rect_with_hole(), None, belief))[0].action == "warn"


def test_inferred_intent_never_warns_when_switched_off():
    belief = IntentBelief("g4", "inferred", "resolved", Relationship(CENTERED, "g4"),
                          probabilities={CENTERED: 0.97, FIXED_LEFT: 0.03}, margin=0.94)
    policy = InterventionPolicy(PolicyConfig(allow_inferred_warnings=False))
    diag = run(rect_with_hole(), None, belief)
    assert policy.decide(diag)[0].action == "silent"
    d, _ = policy.decide(diag, on_request=True)
    assert d.action == "show_on_request" and "inferred" in d.message


def test_inferred_intent_warns_only_above_gate_when_enabled():
    policy = InterventionPolicy(PolicyConfig(allow_inferred_warnings=True))
    weak = IntentBelief("g4", "inferred", "resolved", Relationship(CENTERED, "g4"),
                        probabilities={CENTERED: 0.6, FIXED_LEFT: 0.4}, margin=0.2)
    strong = IntentBelief("g4", "inferred", "resolved", Relationship(CENTERED, "g4"),
                          probabilities={CENTERED: 0.95, FIXED_LEFT: 0.05}, margin=0.9)
    assert policy.decide(run(rect_with_hole(revision=1), None, weak))[0].action == "silent"
    assert policy.decide(run(rect_with_hole(revision=2), None, strong))[0].action == "warn"


def test_invalidate_clears_active_finding():
    policy = InterventionPolicy()
    _, f = policy.decide(run(rect_with_hole(), DEFECT))
    d = policy.invalidate(f.scope, "document closed")
    assert d.action == "clear" and policy.invalidate(f.scope, "again") is None


# ----- declared intent ---------------------------------------------------------------------

def test_store_prefers_specific_and_newer_declarations():
    store = IntentStore()
    scope = Scope("e", "Doc", "Sketch")
    store.declare(TaskDeclaration(CENTERED))
    assert store.lookup(scope, "g4").relation == CENTERED
    store.declare(TaskDeclaration(FIXED_LEFT, target="g4", distance_mm=40))
    assert store.lookup(scope, "g4").relation == FIXED_LEFT
    store.declare(TaskDeclaration(FREE, document="Other"))
    assert store.lookup(scope, "g5").relation == CENTERED
    store.declare(TaskDeclaration(FREE))
    assert store.lookup(scope, "g5").relation == FREE and len(store.all()) == 3


def test_declaration_for_missing_target_is_expired():
    store = IntentStore()
    store.declare(TaskDeclaration(CENTERED, target="g9"))
    assert [d.target for d in store.expired(Scope("e", "D", "S"), ["g4"])] == ["g9"]


def test_incomplete_fixed_offset_and_validation():
    b = declared_belief(TaskDeclaration(FIXED_LEFT), "g4")
    assert b.status == "incomplete" and "missing_distance_from_left" in b.flags
    with pytest.raises(DeclarationError):
        TaskDeclaration("diagonal")
    assert TaskDeclaration.from_dict({"relation": CENTERED, "bogus": 1}).target == ALL_HOLES


# ----- state reducer -----------------------------------------------------------------------

def test_reducer_rejects_stale_and_detects_gaps_and_resync():
    store = StateStore()
    s = Scope("e1", "Doc", "Sketch")
    assert store.accept(rect_with_hole(scope=s, revision=1)).accepted
    assert not store.accept(rect_with_hole(scope=s, revision=1)).accepted
    assert store.accept(rect_with_hole(scope=s, revision=3)).gap
    assert store.history(s)[0].category == "gap"
    r = store.accept(rect_with_hole(scope=Scope("e2", "Doc", "Sketch"), revision=1))
    assert r.resync and r.superseded == s
    assert store.get(s) is None and store.latest(Scope("e2", "Doc", "Sketch")).revision == 1


def test_reducer_derives_actions_from_the_recorded_freecad_trace():
    store = StateStore()
    cats = []
    for line in (FIXTURES / "session_trace.jsonl").read_text().splitlines():
        m = json.loads(line)
        if m["op"] == "snapshot":
            r = store.accept(SketchSnapshot.from_dict(m["snapshot"]))
            assert r.accepted
            if r.snapshot.scope.document == "PartA":
                cats.append([a.category for a in r.actions])
    flat = [c for step in cats for c in step]
    assert flat.count("geometry_added") == 5
    assert "undo" in flat and "redo" in flat and "edit_entered" in flat and "edit_exited" in flat
    resize = cats[5]
    assert sorted(resize) == ["constraint_changed"] + ["geometry_changed"] * 3
    changed = [a for a in store.history(store.scopes()[0]) if a.category == "constraint_changed"]
    assert changed[0].detail["value"] == [80.0, 100.0] and changed[0].detail["name"] == "Width"


def test_close_and_focus():
    store = StateStore()
    s = Scope("e", "Doc", "Sketch")
    store.accept(rect_with_hole(scope=s))
    store.set_focus(s)
    assert store.close("Doc") == [s] and store.focus is None


def test_undo_restoring_a_defect_bypasses_the_cooldown():
    clock = Clock()
    policy = InterventionPolicy(PolicyConfig(cooldown_s=10), clock)
    policy.decide(run(rect_with_hole(revision=1), DEFECT))
    policy.decide(run(rect_with_hole(hole_mode="expression_half", revision=2), DEFECT))
    clock.t = 1
    assert policy.decide(run(rect_with_hole(revision=3, cause="undo"), DEFECT))[0].action == "warn"
