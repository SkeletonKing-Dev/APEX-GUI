"""Replayable checks without a running CAD application (plan step 2).

check_snapshot runs one snapshot plus a declared task through the full symbolic path and returns
a structured report: rule preconditions, current dimensions, proposed change, expected invariant,
outcome, policy decision and hint. run_fixtures is the acceptance gate for the demo fixtures.
"""
from typing import Dict, List, Optional

from . import diagnose, explain
from .contracts import SketchSnapshot
from .fixtures import DEMO_FIXTURES, DemoFixture
from .intent.declared import IntentStore, TaskDeclaration, declared_belief
from .policy import InterventionPolicy


def check_snapshot(snapshot: SketchSnapshot, declaration: Optional[TaskDeclaration],
                   backend: str = "analytic", level: str = explain.DEFAULT_LEVEL,
                   on_request: bool = False, policy: Optional[InterventionPolicy] = None) -> Dict:
    policy = policy or InterventionPolicy()
    store = IntentStore()
    if declaration is not None:
        store.declare(declaration)
    lookup = lambda t: store.lookup(snapshot.scope, t)  # noqa: E731
    diag = diagnose.run(snapshot,
                        belief_for=lambda t: declared_belief(lookup(t), t),
                        declaration_for=lookup,
                        backend=backend, level=level,
                        width_constraint=declaration.width_constraint if declaration else None)
    decision, finding = policy.decide(diag, on_request=on_request)
    return {"diagnosis": diag.to_dict(), "decision": decision.to_dict(),
            "finding": finding.to_dict() if finding else None,
            "declaration": declaration.to_dict() if declaration else None}


def fixture_row(fx: DemoFixture, backend: str = "analytic") -> Dict:
    snap = fx.snapshot()
    auto = check_snapshot(snap, fx.declaration(), backend)
    req = check_snapshot(snap, fx.declaration(), backend, on_request=True)
    evals = auto["diagnosis"]["evaluations"]
    outcome = evals[0]["result"]["outcome"] if evals and evals[0]["result"] else None
    ok = (outcome == fx.expected_outcome and auto["decision"]["action"] == fx.expected_auto
          and req["decision"]["action"] == fx.expected_on_request)
    return {"fixture": fx.to_dict(), "outcome": outcome, "auto": auto["decision"],
            "on_request": req["decision"], "finding": auto["finding"] or req["finding"],
            "diagnosis": auto["diagnosis"], "pass": ok}


def run_fixtures(backend: str = "analytic") -> List[Dict]:
    return [fixture_row(fx, backend) for fx in DEMO_FIXTURES]


def format_report(report: Dict) -> str:
    """Human-readable summary of check_snapshot output."""
    d = report["diagnosis"]
    ctx = d["context"]
    out = ["Scope %(document)s/%(sketch)s" % d["scope"] + " revision %d" % d["revision"], "",
           "Rule %s %s" % (ctx["rule"], ctx["version"])]
    for p in ctx["preconditions"]:
        out.append("  [%s] %s%s" % ("ok" if p["ok"] else "--", p["name"], (": " + p["detail"]) if p["detail"] else ""))
    if ctx["rectangle"]:
        r = ctx["rectangle"]
        out.append("Rectangle x %g..%g (width %g mm), height %g mm" % (r["x_left"], r["x_right"], r["width"], r["height"]))
    for ev in d["evaluations"]:
        b = ev["belief"]
        out += ["", "Target %s at x=%g" % (ev["label"], ev["center"][0]),
                "  intent: %s (%s, %s)" % (b["relation"], b["source"], b["status"])]
        for dr in ev["drivers"]:
            out.append("  driver: %s %s ref=%s value=%s%s" % (dr["constraint"], dr["kind"], dr["reference"], dr["value"],
                                                            (" expr=" + dr["expression"]) if dr["expression"] else ""))
        if ev["request"]:
            e, inv = ev["request"]["edit"], ev["request"]["invariant"]
            out.append("  proposed change: %s %g -> %g mm" % (e["name"], e["from"], e["to"]))
            out.append("  invariant: %s (tolerance %g mm)" % (inv["predicate"], inv["tolerance_mm"]))
        if ev["result"]:
            res = ev["result"]
            out.append("  outcome: %s via %s in %.1f ms%s" % (res["outcome"], res["backend"], res["elapsed_s"] * 1000,
                                                           (" (" + res["reason"] + ")") if res["reason"] else ""))
            if res["after"]:
                a = res["after"]
                out.append("  after edit: centre %g, midpoint %g, deviation %g mm" % (a["x_center"], a["midpoint"], a["deviation_mm"]))
        elif ev["note"]:
            out.append("  " + ev["note"])
    dec = report["decision"]
    out += ["", "Decision: %s (%s)" % (dec["action"], dec["reason"])]
    if report["finding"]:
        out.append("Hint: " + report["finding"]["hint"]["text"])
    elif dec["message"]:
        out.append("Message: " + dec["message"])
    return "\n".join(out)
