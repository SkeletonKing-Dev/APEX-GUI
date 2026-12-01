"""Runs the detached FreeCAD worker when FreeCAD is installed (skipped otherwise)."""
import pytest

from apex.brain.contracts import SketchSnapshot
from apex.brain.sketch.model import SketchModel
from apex.brain.sketches import rect_with_hole
from apex.hosts.freecad.runner import find_freecadcmd, run_job

pytestmark = [pytest.mark.freecad,
              pytest.mark.skipif(find_freecadcmd() is None, reason="FreeCAD not installed")]


def test_detached_resize_matches_analytic_model():
    for mode in ("fixed_left", "expression_half", "free"):
        snap = rect_with_hole(hole_mode=mode)
        result = run_job({"job": "probe", "snapshot": snap.to_dict(),
                          "edit": {"constraint": "c9", "value": 100.0}, "pin": None})
        assert result["ok"], result
        edited = SketchSnapshot.from_dict(result["edited"])
        model = SketchModel(snap, overrides={"c9": 100.0})
        x = model.solve().x
        fc_center = edited.geometry_by_key()["g4"].params["center"][0]
        assert fc_center == pytest.approx(x[model.var("g4", "cx")], abs=1e-6)
