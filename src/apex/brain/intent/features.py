"""Interpretable features for one hole at one committed checkpoint.

The same function serves training and live inference, and uses only information available at the
checkpoint: the current snapshot and the committed action history of its scope. Geometric
resemblance is a weak cue; constraints say what the model enforces (not what the user intends);
edit history can reveal intent (for example re-centring a hole by hand after a resize).
Missing history is masked, never imputed as zero evidence.
"""
import math
from typing import Dict, List, Optional, Sequence

from ..contracts import SemanticAction, SketchSnapshot
from ..graph import ConstraintGraph

FEATURES = (
    "bias",
    "geo_centered",          # weak: centre sits on the midpoint
    "geo_off_center",        # weak: normalized distance from the midpoint
    "geo_round_offset",      # weak: offset from the left edge is a round number
    "con_x_from_left",       # driving x dimension from the left edge or origin
    "con_x_from_right",      # driving x dimension from the right edge
    "con_x_value_is_half",   # that dimension equals half the width (coincidentally centred)
    "con_x_tracks_width",    # x bound to the width by an expression or a symmetric constraint
    "con_x_free",            # nothing fixes the centre's x
    "hist_mask",             # 1 when committed history is available for this checkpoint
    "hist_recentered",       # after a width change the user moved the hole back to the midpoint
    "hist_kept_offset",      # after a width change the offset from the left stayed unchanged
    "hist_x_edits",          # how often the hole's x constraint was edited (0..1)
    "hist_dragged",          # the hole was moved without a constraint
    "hist_x_removed",        # an x constraint on the hole was removed
)


def _round(value: float, step: float = 5.0) -> bool:
    return abs(value - step * round(value / step)) < 1e-6


def extract(snapshot: SketchSnapshot, target: str, history: Optional[Sequence[SemanticAction]],
            graph: Optional[ConstraintGraph] = None) -> Optional[Dict[str, float]]:
    """Feature dict for a hole, or None when the snapshot has no rectangle or no such hole."""
    graph = graph or ConstraintGraph(snapshot)
    rects = graph.rectangles()
    if len(rects) != 1:
        return None
    rect = rects[0]
    hole = next((h for h in graph.holes(rect) if h.key == target), None)
    if hole is None:
        return None
    width = rect.width
    params = graph.width_parameters(rect)
    width_param = params[0] if params else None
    cx = hole.center[0]
    offset = cx - rect.x_left
    off_center = abs(cx - (rect.x_left + rect.x_right) / 2.0) / width

    f = dict.fromkeys(FEATURES, 0.0)
    f["bias"] = 1.0
    f["geo_centered"] = math.exp(-off_center / 0.01)
    f["geo_off_center"] = min(1.0, 2.0 * off_center)
    f["geo_round_offset"] = float(_round(offset))

    x_drivers = [d for d in graph.drivers(target, rect, width_param) if d.axis in ("x", "xy")]
    for d in x_drivers:
        tracks = d.depends_on_width or d.reference == "midpoint"
        if tracks:
            f["con_x_tracks_width"] = 1.0
        elif d.kind == "distance_x" and d.reference in ("left_edge", "origin"):
            f["con_x_from_left"] = 1.0
            if d.value is not None and abs(abs(d.value) - width / 2.0) < 1e-6:
                f["con_x_value_is_half"] = 1.0
        elif d.kind == "distance_x" and d.reference == "right_edge":
            f["con_x_from_right"] = 1.0
            if d.value is not None and abs(abs(d.value) - width / 2.0) < 1e-6:
                f["con_x_value_is_half"] = 1.0
    f["con_x_free"] = float(not x_drivers)

    if history is not None:
        f["hist_mask"] = 1.0
        f.update(_history_features(history, target, snapshot))
    return f


def _history_features(history: Sequence[SemanticAction], target: str, snapshot: SketchSnapshot) -> Dict[str, float]:
    out = {"hist_recentered": 0.0, "hist_kept_offset": 0.0, "hist_x_edits": 0.0, "hist_dragged": 0.0,
           "hist_x_removed": 0.0}
    x_edits = 0
    width_changed_at = None
    for a in history:
        d = a.detail
        if a.category == "constraint_changed" and d.get("name") == "Width":
            width_changed_at = a.revision
            continue
        touches_hole = target in a.entities
        if a.category == "constraint_changed" and touches_hole and d.get("kind") == "distance_x":
            x_edits += 1
            if width_changed_at is not None and a.revision == width_changed_at + 1:
                out["hist_recentered"] = 1.0
        elif a.category == "constraint_removed" and touches_hole and d.get("kind") in ("distance_x", "symmetric"):
            out["hist_x_removed"] = 1.0
        elif a.category == "geometry_changed" and touches_hole:
            out["hist_dragged"] = 1.0
    if width_changed_at is not None and not out["hist_recentered"]:
        hole_moved = any(a.revision >= width_changed_at and target in a.entities
                         and a.category in ("constraint_changed", "geometry_changed") for a in history)
        out["hist_kept_offset"] = float(not hole_moved)
    out["hist_x_edits"] = min(x_edits, 3) / 3.0
    return out


def vector(f: Dict[str, float]) -> List[float]:
    return [f[name] for name in FEATURES]
