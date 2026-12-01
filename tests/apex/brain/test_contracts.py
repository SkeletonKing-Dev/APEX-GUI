import json

import pytest

from apex.brain.contracts import ContractError, Scope, SketchSnapshot
from apex.brain.sketches import rect_with_hole


def test_snapshot_round_trips_through_json():
    snap = rect_with_hole()
    again = SketchSnapshot.from_dict(json.loads(json.dumps(snap.to_dict())))
    assert again.to_dict() == snap.to_dict()
    assert again.scope == Scope("sim", "Exercise", "Sketch")


def test_unknown_values_stay_unknown():
    d = rect_with_hole(with_solver=False).to_dict()
    snap = SketchSnapshot.from_dict(d)
    assert snap.solver.dof is None and snap.solver.fully_constrained is None
    assert snap.solver.status == "unknown"


@pytest.mark.parametrize("mutate, message", [
    (lambda d: d.update(schema="apex.sketch/0"), "schema"),
    (lambda d: d.pop("scope"), "scope"),
    (lambda d: d.update(units="in"), "units"),
    (lambda d: d.update(phase="drawing"), "phase"),
    (lambda d: d["geometry"].append(dict(d["geometry"][0])), "duplicate geometry"),
    (lambda d: d["constraints"][0]["refs"].append({"geometry": "g99", "role": "start"}), "unknown geometry"),
    (lambda d: d["geometry"][4]["params"].pop("radius"), "missing radius"),
    (lambda d: d["constraints"][0]["refs"][0].update(role="middle"), "role"),
])
def test_malformed_snapshots_are_rejected(mutate, message):
    d = rect_with_hole().to_dict()
    mutate(d)
    with pytest.raises(ContractError, match=message):
        SketchSnapshot.from_dict(d)


def test_unknown_native_constraint_type_stays_visible():
    d = rect_with_hole().to_dict()
    d["constraints"][0].update(kind="weird", native_type="SnellsLaw")
    snap = SketchSnapshot.from_dict(d)
    assert snap.constraints[0].kind == "unknown" and snap.constraints[0].native_type == "SnellsLaw"
