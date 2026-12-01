"""Reviewed hint templates keyed by relationship, evidence status and feedback level.

Only facts from the graph and the probe result are used. A later local language model may
rephrase these, but the template stays the fallback and the probe stays authoritative.
"""
from typing import Dict, List, Optional

from .graph import Driver
from .records import CENTERED, FIXED_LEFT, FIXED_RIGHT, ProbeResult, Relationship

LEVELS = ("instructional", "socratic", "confirmatory")
DEFAULT_LEVEL = "instructional"


def mm(v: float) -> str:
    return "%g" % round(v, 3)


def describe_driver(d: Driver) -> str:
    name = d.detail.get("name") or d.constraint
    where = {"left_edge": "the left edge", "right_edge": "the right edge", "origin": "the sketch origin",
             "midpoint": "the midpoint between opposite corners"}.get(d.reference, d.reference.replace("_", " "))
    if d.kind == "distance_x":
        if d.expression:
            return "%s (%s) positions the hole centre from %s by the expression %s." % (
                name, d.constraint, where, d.expression.lstrip("."))
        return "%s (%s) fixes the hole centre %s mm from %s." % (name, d.constraint, mm(abs(d.value)), where)
    if d.kind == "symmetric":
        return "%s (%s) keeps the hole centre symmetric about %s." % (name, d.constraint, where)
    if d.kind == "coincident":
        return "%s (%s) makes the hole centre coincide with another point." % (name, d.constraint)
    if d.kind == "block":
        return "%s (%s) blocks the hole in place." % (name, d.constraint)
    return "%s (%s, %s) constrains the hole centre." % (name, d.constraint, d.kind)


def facts(rel: Relationship, drivers: List[Driver], result: Optional[ProbeResult],
          width_name: str, width_value: float) -> List[str]:
    out = ["%s sets the rectangle width to %s mm." % (width_name, mm(width_value))]
    x_drivers = [d for d in drivers if d.axis in ("x", "xy", "mixed")]
    if x_drivers:
        out += [describe_driver(d) for d in x_drivers]
    else:
        out.append("No constraint fixes the hole centre's horizontal position.")
    if result and result.after:
        a, b = result.before, result.after
        out.append("Resizing %s from %s to %s mm moves the midpoint from %s to %s mm; the hole centre "
                   "goes from %s to %s mm." % (width_name, mm(a["width"]), mm(b["width"]),
                                               mm(a["midpoint"]), mm(b["midpoint"]), mm(a["x_center"]),
                                               mm(b["x_center"])))
    return out


def _fix_advice(rel: Relationship) -> str:
    if rel.relation == CENTERED:
        return "If you want the hole to stay centred, tie its position to the sketch midpoint."
    side = "left" if rel.relation == FIXED_LEFT else "right"
    return "If you want it to stay %s mm from the %s edge, dimension it from the %s edge." % (
        mm(rel.distance_mm), side, side)


def _how(rel: Relationship) -> str:
    if rel.relation == CENTERED:
        return ("For example, bind its horizontal dimension to the expression Width / 2, or make it "
                "symmetric between opposite corners.")
    return "For example, add a horizontal distance from the %s edge to the hole centre." % (
        "left" if rel.relation == FIXED_LEFT else "right")


def hint(rel: Relationship, result: ProbeResult, level: str = DEFAULT_LEVEL) -> Dict:
    """Title, text and short lines for a warning about a verified (or possible) violation."""
    level = level if level in LEVELS else DEFAULT_LEVEL
    a, b = result.before, result.after
    w0, w1 = mm(a["width"]), mm(b["width"])
    grow = "increase" if b["width"] > a["width"] else "decrease"
    off = mm(abs(b["deviation_mm"]))
    can_move = result.outcome == "possible_violation"
    witness = (result.witness or {}).get("measure") or b

    if can_move:
        title = "The hole can drift when the width changes"
        if rel.relation == CENTERED:
            consequence = ("If you %s the width from %s to %s mm, nothing holds the hole's horizontal "
                           "position, so it can move: it could end up %s mm from the left edge while the "
                           "new midpoint is %s mm from the left edge."
                           % (grow, w0, w1, mm(witness["offset_left"]), mm(witness["midpoint"])))
        else:
            consequence = ("If you %s the width from %s to %s mm, nothing holds the hole's horizontal "
                           "position, so it can move away from %s mm: it could end up %s mm from the "
                           "left edge." % (grow, w0, w1, mm(rel.distance_mm), mm(witness["offset_left"])))
    else:
        title = "The hole will not keep its intended position"
        if rel.relation == CENTERED:
            consequence = ("If you %s the width from %s to %s mm, the hole stays %s mm from the left "
                           "edge. The new midpoint is %s mm from the left edge."
                           % (grow, w0, w1, mm(b["offset_left"]), mm(b["midpoint"])))
        elif rel.relation == FIXED_LEFT:
            consequence = ("If you %s the width from %s to %s mm, the hole moves to %s mm from the "
                           "left edge instead of staying at %s mm."
                           % (grow, w0, w1, mm(b["offset_left"]), mm(rel.distance_mm)))
        else:
            consequence = ("If you %s the width from %s to %s mm, the hole ends up %s mm from the "
                           "right edge instead of %s mm."
                           % (grow, w0, w1, mm(b["offset_right"]), mm(rel.distance_mm)))

    if level == "socratic":
        text = ("When the width changes from %s to %s mm, where should this hole be? Look at what "
                "currently fixes its horizontal position." % (w0, w1))
    elif level == "confirmatory":
        verb = "can move" if can_move else "ends"
        text = "Width %s → %s mm: hole %s %s mm from where it should be (%s)." % (
            w0, w1, verb, off, rel.text())
    else:
        text = "%s %s %s" % (consequence, _fix_advice(rel), _how(rel))
    return {"level": level, "title": title, "text": text,
            "lines": [title, consequence if level != "confirmatory" else text],
            "wording": "can move" if can_move else "will"}


def confirmation(rel: Relationship, result: ProbeResult) -> str:
    a, b = result.before, result.after
    return "Checked: when the width changes from %s to %s mm the hole keeps its position (%s); it is at %s mm." % (
        mm(a["width"]), mm(b["width"]), rel.text(), mm(b["x_center"]))


def clarification(target_label: str, offset_left: Optional[float]) -> str:
    if offset_left is None:
        return "When the width changes, should this %s stay centred or stay a fixed distance from an edge?" % target_label
    return ("When the width changes, should this %s stay centred or stay %s mm from the left edge?"
            % (target_label, mm(offset_left)))


def inconclusive(reason: str) -> str:
    return "Could not verify this hole's behaviour: %s." % reason
