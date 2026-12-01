"""Recorded FreeCAD captures agree with the contract, the builders and the analytic model."""
import json
from collections import defaultdict
from pathlib import Path

import pytest

from apex.brain.contracts import SketchSnapshot
from apex.brain.graph import ConstraintGraph
from apex.brain.sketch.model import SketchModel
from apex.brain.sketches import HOLE_MODES, rect_with_hole

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "freecad"
EXERCISES = json.loads((FIXTURES / "exercises.json").read_text())
TRACE = [json.loads(line) for line in (FIXTURES / "session_trace.jsonl").read_text().splitlines()]


def structure(snap: SketchSnapshot):
    return ([(g.key, g.kind, g.construction) for g in snap.geometry],
            [(c.key, c.kind, [(r.geometry, r.role) for r in c.refs], c.value, c.name, c.expression,
              c.driving) for c in snap.constraints])


@pytest.mark.parametrize("mode", list(HOLE_MODES))
def test_capture_matches_builder(mode):
    captured = SketchSnapshot.from_dict(EXERCISES[mode])
    assert structure(captured) == structure(rect_with_hole(hole_mode=mode))
    assert captured.platform == "freecad" and captured.complete


@pytest.mark.parametrize("mode", list(HOLE_MODES))
def test_analytic_dof_matches_freecad(mode):
    captured = SketchSnapshot.from_dict(EXERCISES[mode])
    assert SketchModel(captured).dof() == captured.solver.dof


@pytest.mark.parametrize("mode", list(HOLE_MODES))
def test_graph_resolves_rule_inputs_from_capture(mode):
    g = ConstraintGraph(SketchSnapshot.from_dict(EXERCISES[mode]))
    rect = g.rectangles()[0]
    assert rect.width == pytest.approx(80.0)
    assert [h.key for h in g.holes(rect)] == ["g4"]
    assert g.width_parameters(rect)[0].name == "Width"


def snapshots():
    return [SketchSnapshot.from_dict(m["snapshot"]) for m in TRACE if m["op"] == "snapshot"]


def test_trace_revisions_are_monotonic_per_scope():
    seen = defaultdict(list)
    for s in snapshots():
        seen[s.scope].append(s.revision)
    assert len(seen) == 2
    for revisions in seen.values():
        assert revisions == sorted(revisions) and len(set(revisions)) == len(revisions)
    assert [s.action_seq for s in snapshots()] == sorted(s.action_seq for s in snapshots())


def test_same_named_sketches_in_two_documents_stay_distinct():
    scopes = {s.scope for s in snapshots()}
    assert {s.sketch for s in scopes} == {"Sketch"}
    assert {s.document for s in scopes} == {"PartA", "PartB"}


def test_trace_records_resize_undo_and_redo():
    part_a = [s for s in snapshots() if s.scope.document == "PartA"]
    widths = [next((c.value for c in s.constraints if c.name == "Width"), None) for s in part_a]
    causes = [s.cause for s in part_a]
    assert widths[4:9] == [80.0, 100.0, 80.0, 100.0, 80.0]
    assert causes[5:9] == ["commit", "undo", "redo", "undo"]
    assert causes[0] == "edit_enter" and causes[-1] == "edit_exit"


def test_focus_follows_edit_mode():
    focus = [m["scope"] for m in TRACE if m["op"] == "focus"]
    assert [(f["document"], f["sketch"]) for f in focus] == [
        ("PartA", "Sketch"), ("PartB", "Sketch"), ("PartA", "Sketch"), (None, None)]
