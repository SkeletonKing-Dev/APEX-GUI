"""Design-intent logic for the desktop Diagnostic brain page. Pure (no Qt), so it is unit-tested.

The page shows one dropdown. Choosing an entry applies it at once (no separate "set" button).
"Auto" means no declaration: the brain infers the intent and the page shows what it inferred.
The brain's "intent" step tells the page what is in force, so a change made in a CAD dock or the
dashboard is mirrored in the dropdown. The FreeCAD dock has its own copy of this logic in its plugin.
"""
AUTO = None
FIXED = ("fixed_offset_from_left", "fixed_offset_from_right")

RELATIONS = [("Auto (infer from the sketch)", AUTO), ("Stay centred", "centered_between_sides"),
             ("Fixed from left edge", "fixed_offset_from_left"),
             ("Fixed from right edge", "fixed_offset_from_right"), ("Free to move", "free_position")]
LEVELS = [("Instructional", "instructional"), ("Socratic", "socratic"), ("Confirmatory", "confirmatory")]
SOURCE_TEXT = {"declared": "set by you", "inferred": "inferred", "none": "not set"}


def intent_message(relation, distance_mm):
    """The request sent when the dropdown or distance changes."""
    if relation is AUTO:
        return {"action": "clear_intent"}
    msg = {"action": "intent", "relation": relation, "source": "learner"}
    if relation in FIXED:
        msg["distance_mm"] = float(distance_mm)
    return msg


def measured_offset(view, relation):
    """The first hole's current distance from the edge the relation names, or None."""
    if not view or relation not in FIXED:
        return None
    key = "offset_left_mm" if relation == "fixed_offset_from_left" else "offset_right_mm"
    for hole in view.get("holes", []):
        if hole.get(key) is not None:
            return float(hole[key])
    return None


def selection(view):
    """(relation, distance_mm) the dropdown should show for the brain's intent view."""
    declared = (view or {}).get("declared")
    if not declared:
        return AUTO, None
    return declared.get("relation"), declared.get("distance_mm")


def describe(view):
    """Lines for the page: a headline, then one line per hole with source and confidence."""
    if not view:
        return ["Open a sketch with a rectangle and holes."], []
    rows = []
    for hole in view.get("holes", []):
        source = hole.get("source", "none")
        conf = ""
        if source == "inferred" and hole.get("p") is not None:
            conf = " · %d%%" % round(100 * hole["p"])
        rows.append({"label": hole.get("label", hole.get("target", "hole")), "text": hole.get("text", ""),
                     "source": source, "detail": SOURCE_TEXT.get(source, source) + conf,
                     "status": hole.get("status", "")})
    headline = view.get("headline", "")
    if not view.get("declared") and any(r["source"] == "inferred" and r["status"] == "resolved" for r in rows):
        headline += "  (experimental)" if view.get("inferred_warnings") else "  (shown only)"
    return [headline], rows


class Echo:
    """Ignores intent views that still show the old value right after the learner changed it."""

    def __init__(self, clock, window_s=2.0):
        self._clock = clock
        self._window = window_s
        self._sent = None

    def sent(self, relation):
        self._sent = (relation, self._clock())

    def accept(self, relation):
        if self._sent is None:
            return True
        want, at = self._sent
        if relation == want or self._clock() - at > self._window:
            self._sent = None
            return True
        return False
