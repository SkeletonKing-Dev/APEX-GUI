"""What intent the brain is using for a sketch, in a form a UI can show directly.

One summary per diagnosis: the declared intent (if any) and, per hole, the belief actually used,
whether declared or inferred, with its probability, and the hole's measured offsets so a UI can
prefill a fixed-offset distance. Pure function of a diagnosis; no state.
"""
from typing import Dict, List, Optional

from ..records import FIXED_LEFT, FIXED_RIGHT, RELATION_TEXT, UNKNOWN
from .declared import TaskDeclaration

SHORT = {
    "centered_between_sides": "stay centred",
    "fixed_offset_from_left": "fixed from left edge",
    "fixed_offset_from_right": "fixed from right edge",
    "free_position": "free to move",
    "unknown": "unknown",
}


def relation_text(relation: str, distance_mm: Optional[float] = None) -> str:
    if relation in (FIXED_LEFT, FIXED_RIGHT) and distance_mm is not None:
        return "%g mm from the %s edge" % (distance_mm, "left" if relation == FIXED_LEFT else "right")
    return SHORT.get(relation, RELATION_TEXT.get(relation, relation))


def _hole(ev, rect) -> Dict:
    b = ev.belief
    rel = b.relationship
    probs = b.probabilities or {}
    top = max(probs.values()) if probs else None
    if rel is not None and b.status == "resolved":
        text = relation_text(rel.relation, rel.distance_mm)
    elif b.status == "ambiguous" and probs:
        ranked = sorted(probs.items(), key=lambda kv: -kv[1])[:2]
        text = "unsure: %s or %s" % (SHORT.get(ranked[0][0], ranked[0][0]), SHORT.get(ranked[1][0], ranked[1][0]))
    elif b.status == "incomplete":
        text = "needs a distance"
    else:
        text = "not set"
    offsets = {}
    if ev.center and rect is not None:
        offsets = {"offset_left_mm": round(ev.center[0] - rect.x_left, 3),
                   "offset_right_mm": round(rect.x_right - ev.center[0], 3)}
    return dict({"target": ev.target, "label": ev.label, "source": b.source, "status": b.status,
                 "relation": rel.relation if rel else UNKNOWN,
                 "distance_mm": rel.distance_mm if rel else None,
                 "p": round(top, 3) if top is not None else None,
                 "margin": round(b.margin, 3) if b.margin is not None else None,
                 "text": text, "evidence": list(b.evidence[:3]), "flags": list(b.flags)}, **offsets)


def summarize(diagnosis, declaration: Optional[TaskDeclaration], inferred_warnings: bool) -> Dict:
    """diagnosis: apex.brain.diagnose.Diagnosis. declaration: the sketch-wide declaration in force."""
    rect = diagnosis.context.rectangle
    holes: List[Dict] = [_hole(ev, rect) for ev in diagnosis.evaluations]
    declared = None
    if declaration is not None:
        declared = {"relation": declaration.relation, "distance_mm": declaration.distance_mm,
                    "source": declaration.source, "exercise": declaration.exercise,
                    "text": relation_text(declaration.relation, declaration.distance_mm)}
    if declared:
        headline = "Declared: holes %s" % declared["text"]
    elif not holes:
        headline = "No holes to check" if diagnosis.context.applicable else "Sketch not supported yet"
    else:
        inferred = [h for h in holes if h["source"] == "inferred"]
        if inferred and all(h["status"] == "resolved" for h in inferred):
            parts = sorted({"%s%s" % (h["text"], " (%d%%)" % round(100 * h["p"]) if h["p"] is not None else "")
                            for h in inferred})
            headline = "Inferred: holes " + "; ".join(parts)
        elif inferred:
            headline = "Inferred: unsure, set the intent to check"
        else:
            headline = "No intent: choose one or load the learned model"
    return {"scope": diagnosis.snapshot.scope.to_dict(), "revision": diagnosis.snapshot.revision,
            "declared": declared, "holes": holes, "headline": headline,
            "inferred_warnings": bool(inferred_warnings)}
