"""One synchronous diagnosis pass over an accepted snapshot.

    snapshot -> rule context (graph, preconditions) -> per target: intent belief -> probe plan
             -> probe result -> finding with facts, anchor and hint

The pass has no memory. Suppression, dismissal and the decision to show anything belong to the
intervention policy; scoping, staleness and threading belong to the service.
"""
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from . import explain, probe
from .contracts import SketchSnapshot
from .graph import Driver
from .intent.declared import TaskDeclaration
from .records import Finding, IntentBelief, ProbeRequest, ProbeResult
from .rules import hole_position as rule

BeliefFn = Callable[[str], IntentBelief]
DeclFn = Callable[[str], Optional[TaskDeclaration]]


@dataclass
class TargetEvaluation:
    target: str
    label: str
    belief: IntentBelief
    drivers: List[Driver] = field(default_factory=list)
    request: Optional[ProbeRequest] = None
    result: Optional[ProbeResult] = None
    finding: Optional[Finding] = None
    status: str = "skipped"   # probed | no_intent | not_checkable | expired | skipped
    note: str = ""
    center: Optional[List[float]] = None
    radius: Optional[float] = None

    def to_dict(self) -> Dict:
        return {"target": self.target, "label": self.label, "belief": self.belief.to_dict(),
                "drivers": [d.to_dict() for d in self.drivers],
                "request": self.request.to_dict() if self.request else None,
                "result": self.result.to_dict() if self.result else None,
                "finding": self.finding.to_dict() if self.finding else None,
                "status": self.status, "note": self.note, "center": self.center, "radius": self.radius}


@dataclass
class Diagnosis:
    snapshot: SketchSnapshot
    context: rule.RuleContext
    evaluations: List[TargetEvaluation]
    timings_ms: Dict[str, float]

    def to_dict(self) -> Dict:
        return {"scope": self.snapshot.scope.to_dict(), "revision": self.snapshot.revision,
                "context": self.context.to_dict(),
                "evaluations": [e.to_dict() for e in self.evaluations],
                "timings_ms": self.timings_ms}


def run(snapshot: SketchSnapshot, belief_for: BeliefFn, declaration_for: DeclFn,
        backend: str = "analytic", level: str = explain.DEFAULT_LEVEL,
        width_constraint: Optional[str] = None) -> Diagnosis:
    timings: Dict[str, float] = {}
    t = time.perf_counter()
    ctx = rule.analyse(snapshot, width_constraint)
    timings["graph_and_rule"] = (time.perf_counter() - t) * 1000
    evaluations: List[TargetEvaluation] = []
    if not ctx.applicable:
        return Diagnosis(snapshot, ctx, evaluations, timings)

    t_intent = t_probe = 0.0
    for hole in ctx.holes:
        t = time.perf_counter()
        belief = belief_for(hole.key)
        decl = declaration_for(hole.key)
        t_intent += time.perf_counter() - t
        ev = TargetEvaluation(hole.key, "hole %s" % hole.key, belief, ctx.drivers(hole.key),
                              center=list(hole.center), radius=hole.radius)
        evaluations.append(ev)
        rel = belief.relationship
        if belief.status == "expired":
            ev.status, ev.note = "expired", "the declared target no longer exists"
            continue
        if rel is None or belief.status in ("unknown", "ambiguous"):
            ev.status, ev.note = "no_intent", "no usable intent for this hole"
            continue
        if not rel.checkable:
            ev.status = "not_checkable"
            ev.note = ("free position requested" if rel.relation == "free_position"
                       else "relationship is incomplete")
            continue
        t = time.perf_counter()
        ev.request = rule.plan_probe(ctx, hole, rel, decl, backend)
        ev.result = probe.run(ev.request, snapshot, ctx.rectangle.left, ctx.rectangle.right)
        t_probe += time.perf_counter() - t
        ev.status = "probed"
        if ev.result.outcome in ("violated", "possible_violation"):
            ev.finding = make_finding(snapshot, ctx, ev, level)
    timings["intent"] = t_intent * 1000
    timings["probe"] = t_probe * 1000
    return Diagnosis(snapshot, ctx, evaluations, timings)


def make_finding(snapshot: SketchSnapshot, ctx: rule.RuleContext, ev: TargetEvaluation,
                 level: str) -> Finding:
    rel = ev.belief.relationship
    result = ev.result
    width = ctx.width
    fact_lines = explain.facts(rel, ev.drivers, result, width.name or width.constraint, ctx.rectangle.width)
    witness_measure = (result.witness or {}).get("measure") or result.after
    anchor = {"space": "sketch", "target": ev.target, "center": ev.center,
              "radius": max(ev.radius * 1.6, ev.radius + 2.0),
              "expected_x_after": result.after.get("expected_x"),
              "witness_x_after": witness_measure.get("x_center")}
    return Finding(snapshot.scope, snapshot.revision, rule.RULE_ID, rule.RULE_VERSION, ev.target,
                   result.outcome, ev.belief.source, rel, fact_lines, result.to_dict(), anchor,
                   explain.hint(rel, result, level))
