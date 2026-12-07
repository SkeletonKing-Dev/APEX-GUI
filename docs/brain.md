# The APEX brain: how the code implements the plan

Reference: `neurosymbolic/apex-gui-diagnostic-architecture.md` (plan) and its brain diagrams.

## Runtime path

    FreeCAD Sketcher
      └─ plugins/freecad/Cangi/cangi_freecad/snapshot.py, watcher.py    (read-only capture)
           ── {"op":"snapshot"} {"op":"focus"} {"op":"scope_closed"} {"op":"diagnostic"} over TCP ──
      cangi hub ─► apex.brain.service.DiagnosticService
           state.StateStore.accept          scope, revision, gap/resync, semantic actions
           intent.learned.observe           temporal belief, once per committed revision
           (worker) diagnose.run            graph → intent → rule → probe → finding
           policy.InterventionPolicy        the only decision to show anything
           _render → "diag:" steps (scope + revision routed) → cangi presenter → overlay frame
      plugin plan.plan(steps, active)       drops steps for another sketch or an older revision
      Hud: Coin3D ring + dock text; sends {"op":"rendered"} for timing

## Plan components and where they live

| Plan component | Code | Notes |
|---|---|---|
| CAD adapter | `cangi_freecad/snapshot.py`, `watcher.py` | No `solve()` or recompute on the live document. Debounced, waits for pending transactions, keeps undo/redo/edit causes, new epoch on reconnect. |
| `SketchSnapshot`, `Geometry`, `Constraint`, `SemanticAction` | `brain/contracts.py` | `apex.sketch/1`. Unknown stays `None`. Unknown native constraint types stay visible. |
| State reducer | `brain/state.py` | Rejects stale and duplicate revisions. A gap breaks temporal continuity. A new epoch resyncs. Actions come from snapshot diffs. |
| Constraint graph | `brain/graph.py` | Keeps appearance (looks centred), enforcement (dimension from the left) and dependencies (expressions) separate. |
| Intent resolver | `brain/intent/declared.py`, `intent/learned.py` | A declaration is authoritative, scoped and superseding, and expires when its target disappears. A learned belief is calibrated and abstains. |
| Rule engine | `brain/rules/hole_position.py` | Capabilities, preconditions, width-parameter resolution, edit scenario and invariant. |
| Counterfactual evaluator | `brain/probe/analytic.py`, `probe/freecad.py` | Baseline validation, edit, solve and invariant check. `violated` only when the centre is determined; otherwise `possible_violation` with a verified feasible witness. Inconclusive outside the supported subset. |
| Intervention policy | `brain/policy.py` | Plan decision table: one finding per sketch, deduplication, dismissal, flapping cooldown (undo/redo exempt), inferred-intent gate (min p 0.85, margin 0.3) on by default since 2026-12-04, experimental. |
| Explanation and HUD | `brain/explain.py`, `service._render`, plugin `hud.py`/`plan.py`/`panel.py` | Reviewed templates in instructional, Socratic and confirmatory forms. The scope is checked at publication and again at render. |
| Replay and evaluation store | `brain/replay.py`, `apex run --record`, `apex replay` | Opt-in. Records inputs and decisions; a replay must reproduce every recorded decision. |

## Decisions made while implementing

- **Analytic probe live, FreeCAD as verifier.** A FreeCAD process start costs about 2.7 s and the
  analytic model about 6 ms. `apex verify` shows they agree on every fixture. `--backend freecad` is
  available for live use.
- **Determinedness, not DoF, separates "will" from "can".** A coordinate is free when its unit vector
  is outside the row space of the constraint Jacobian at the solved state. Sketch-wide DoF would
  call any under-constrained sketch "can move".
- **Undo and redo bypass the flapping cooldown.** In the GUI smoke test, undoing a fix restores
  the defect deliberately, so the hint must come back.
- **The learned model's "unknown" is abstention.** The classifier scores three relationships. A
  calibrated probability and margin gate decides whether to commit; on the identifiability slice the
  temporal model abstains on 84–93% of checkpoints (synthetic test and unfamiliar splits).
- **The dashboard is decoupled.** It talks to `apex.brain.api` over HTTP and Server-Sent Events. The
  simulated host speaks the plugin protocol, so the same brain path runs either way.

## Gates from the plan, and their status

| Gate | Evidence | Status |
|---|---|---|
| State fidelity | `tests/apex/fixtures/freecad/*`: captures match the builders, analytic DoF equals FreeCAD DoF, and the recorded session keeps scopes distinct through resize, undo and redo | met for rule 1 |
| Diagnostic correctness | `apex fixtures` 8/8, `apex verify` 8/8 against FreeCAD 1.1.3 (`docs/evidence/verify-freecad.txt`) | met |
| Live demonstration | `tools/run_gui_smoke.py` (`docs/evidence/gui-smoke.txt`): warning drawn, fix clears it, undo restores it, dismiss, edit exit; stale-revision and document-switch races in `tests/apex/brain/test_service.py`; replay reproducible | met (offscreen GUI; record a screen demo on the presentation laptop) |
| Learned release | `docs/evidence/intent-eval.txt` | not met: synthetic data only. Inferred warnings are on by team decision (experimental, labelled in both UIs); `--no-inferred-warnings` gives the plan's declared-only release |

## Next steps (FYP-2)

1. A consented pilot that records real FreeCAD sessions with stated intent (`apex run --record`) and
   retrains with `apex train-intent` on real data. The splits, metrics and gate are already in place.
2. Rule families for construction fragility and reference attachment.
3. A second host through the snapshot contract.
4. Pedagogy: BKT once instructors define the skills, then local RAG and voice as delivery features.
