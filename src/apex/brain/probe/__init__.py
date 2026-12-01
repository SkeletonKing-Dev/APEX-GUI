"""Bounded counterfactual evaluators. Every backend returns the same ProbeResult record."""
from ..contracts import SketchSnapshot
from ..records import ProbeRequest, ProbeResult

BACKENDS = ("analytic", "freecad")


def run(request: ProbeRequest, snapshot: SketchSnapshot, left: str, right: str) -> ProbeResult:
    if request.backend == "freecad":
        from . import freecad
        return freecad.evaluate(request, snapshot, left, right)
    from . import analytic
    return analytic.evaluate(request, snapshot, left, right)
