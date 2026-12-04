# APEX GUI

An on-device CAD tutor. While a learner builds a FreeCAD sketch, APEX GUI observes the sketch,
works out which design relationship they want to keep, tests a relevant change on a detached
copy, and, when the evidence supports it, highlights the affected geometry and explains the
consequence inside FreeCAD. The learner's document is never modified.

FYP-1 Final milestone: the first demonstrable release of the diagnostic brain (plan steps 1–3),
a learned-intent prototype (step 4, experimental), and a local dashboard for presentations.
The plan of record is `../neurosymbolic/apex-gui-diagnostic-architecture.md`. How the code maps to
it is in [docs/brain.md](docs/brain.md).

| Package | Role |
|---|---|
| `cangi` | Telemetry module: CAD plugins, shared event schema, bus, TCP hub, overlay frames. Transport only. See [docs/cangi.md](docs/cangi.md). |
| `apex.brain` | Neuro-symbolic diagnostic core: snapshot contract, state reducer, constraint graph, declared and learned intent, rule, detached probes, intervention policy, hints, replay. |
| `apex.dashboard` | Local presentation UI. Uses only `apex.brain.api`, so it can be replaced or moved into the FreeCAD dock. |
| `apex.hosts` | Detached FreeCAD worker (verification, fixtures) and a simulated CAD host. |
| `apex.guide` | Temporary LLM walkthrough from the mid-evaluation. Off by default and online, so keep it out of the offline demo. |

## Setup

Requires Python 3.10+ and [uv](https://docs.astral.sh/uv/). The runtime has no third-party dependencies.

    uv sync
    uv run pytest

FreeCAD 1.1 is needed for the live HUD and for verification. The tools find `freecadcmd` on `PATH`,
a FreeCAD AppImage under `~/Applications`, or whatever `APEX_FREECAD` points to (freecadcmd or an
AppImage).

Install the FreeCAD plugin by linking `plugins/freecad/Cangi` into FreeCAD's `Mod` folder (the path
is printed by `App.getUserAppDataDir()` in the FreeCAD Python console):

    ln -sfn "$PWD/plugins/freecad/Cangi" ~/.local/share/FreeCAD/v1-1/Mod/Cangi

## Running

    uv run apex run --dashboard --open                       # brain + hub + dashboard
    uv run apex run --dashboard --exercise plate_centred_hole  # declare an exercise at start
    uv run apex run --record session.jsonl                   # opt-in local replay record

Start FreeCAD. The plugin connects to 127.0.0.1:8765. Open a sketch. The **APEX** dock has a
**Design intent** section where you set the intent, run **Check now**, **Dismiss hint** and choose
the hint level. The dashboard (http://127.0.0.1:8770/) follows the sketch being edited and also has
a simulated CAD host, so the demo works without FreeCAD.

Other commands:

| Command | What it does |
|---|---|
| `apex check SNAPSHOT.json --intent centered` | Check one recorded snapshot without CAD; prints preconditions, dimensions, the proposed change, the invariant, the outcome, the decision and the hint (`--json` for the full record). |
| `apex check --fixture genuine_defect` | The same, for a built-in demo fixture. |
| `apex fixtures` | Runs the first-demo fixtures and reports pass or fail (the acceptance gate). |
| `apex verify` | Cross-checks the analytic probe against a detached FreeCAD process on every fixture. |
| `apex replay session.jsonl` | Replays a recording through a fresh brain and checks that every recorded decision reproduces. |
| `apex train-intent` | Retrains the learned intent model on synthetic sessions and writes the artifact and report. |
| `uv run python tools/run_gui_smoke.py` | Drives a real FreeCAD GUI session (offscreen, isolated user directory) against the brain. |
| `uv run python tools/record_freecad_fixtures.py` | Re-records the FreeCAD capture fixtures. |

Useful `apex run` flags: `--backend freecad` (live probes in a detached FreeCAD process; slow),
`--level socratic|confirmatory`, `--no-inferred`, `--allow-inferred-warnings` (experimental, off by
default), `--no-brain` (telemetry only), `--guide` (LLM guide using the endpoint in `.env`),
and `--voice` (local Whisper transcription for the guide).

### Ask by voice in FreeCAD

1. Install the FreeCAD Mod from this checkout and make sure `parec` is available on Linux.
2. Install the speech extra with `uv sync --extra voice` and configure your guide endpoint in `.env`.
3. Start the guide with `uv run --extra voice --env-file .env apex run --guide --voice`.
4. In FreeCAD, hold **Alt+Space** while speaking, then release **Space** to submit. The shortcut
   opens the APEX dock if it is hidden. **Hold to Ask** in the dock works too.

If Alt+Space opens the desktop window menu, reassign that desktop shortcut to free the combination
for FreeCAD. On Cinnamon, look for **Activate the window menu** in Keyboard Shortcuts.

Whisper runs locally and downloads its model on first use. Set `CANGI_WHISPER_MODEL` to a cached
model directory to use it offline. The guide endpoint receives the transcript and the same CAD
context as a typed question. The walkthrough displays steps and highlights tools for you to use.
For a small local answer model, set `CANGI_LLM_COMPACT=1` in `.env` for shorter walkthrough replies.

## What the brain does (first release)

Rule 1 covers a rectangle with circular holes in FreeCAD Sketcher. For each hole it asks: if the
width changes, does the hole keep the relationship the learner wants, namely staying centred, a
fixed offset from the left or right edge, or free?

| Fixture | Construction | Intent | Result |
|---|---|---|---|
| Genuine defect | 40 mm from the left edge | centred | warns: stays at 40 while the midpoint moves to 50 |
| Valid alternative | 40 mm from the left edge | 40 mm from left | silent (identical observations to the defect) |
| Robust alternative | `Width / 2` expression, or symmetry | centred | silent |
| Unintended freedom | x unconstrained | centred | warns that the hole **can move**, with a feasible witness |
| Intentionally free / no intent | any | free / none | silent; offers a clarifying question on request |
| Still drawing | mid-edit | centred | waits |

Evidence from this milestone is in [docs/evidence](docs/evidence):
- all 8 fixtures agree with FreeCAD 1.1.3 run in a detached process;
- the FreeCAD GUI smoke test passes, with a median receive→decision time of about 14 ms and publish→render of about 14 ms;
- the learned-intent evaluation report, on synthetic data only.

## Layout

    src/cangi/                 telemetry module (docs/cangi.md)
    src/apex/
      app.py, cli.py           composition root, `apex` command
      brain/
        contracts.py           apex.sketch/1 snapshot, scope, refs, semantic actions
        records.py             relationships, beliefs, probe requests/results, findings, decisions
        state.py               revisioned reducer: stale, gap and resync handling, action diffs
        graph.py               typed constraint graph: rectangle, holes, width parameter, drivers
        sketch/                expression evaluator, linear algebra, FreeCAD-compatible solver model
        intent/declared.py     exercise and learner declarations (authoritative)
        intent/features.py     interpretable features with history mask
        intent/model.py        softmax scorer, HMM filter, calibration, abstention, metrics
        intent/synth.py        simulated learner sessions (development data only)
        intent/train.py        grouped splits, evaluation protocol, artifact
        intent/learned.py      live inferrer
        intent/models/         trained artifact (intent-0.1.0-synthetic)
        rules/hole_position.py rule 1: preconditions, edit scenario, invariant
        probe/                 analytic and detached-FreeCAD backends
        policy.py              warn / clarify / on request / silent / clear
        explain.py             reviewed hint templates per feedback level
        diagnose.py            one diagnosis pass
        service.py             scoped, stale-safe live service
        replay.py              opt-in recording and reproducibility replay
        check.py, fixtures.py  CLI checks and the demo fixtures
        exercises/             bundled exercise declarations
        api.py                 JSON facade for user interfaces
      dashboard/               local UI (server.py + static/)
      hosts/freecad/           detached freecadcmd worker and runner
      hosts/sim.py             simulated CAD host
      guide/                   temporary LLM guide (off by default)
    plugins/freecad/Cangi/     FreeCAD Mod (telemetry, snapshot adapter, HUD, dock)
    tools/                     fixture recording and the FreeCAD GUI smoke test
    tests/
      cangi/                   telemetry module tests
      apex/brain/              brain unit and service tests
      apex/fixtures/freecad/   FreeCAD 1.1.3 captures and a recorded editing session
      apex/                    CLI, dashboard and end-to-end pipeline tests
    docs/                      brain design notes, demo script, evidence, screenshots

## Tests

    uv run pytest                      everything (FreeCAD tests are skipped when FreeCAD is missing)
    uv run pytest -m "not freecad"     no FreeCAD process
    uv run pytest tests/apex/brain     brain only

## Known limits

- Rule 1 only: axis-aligned rectangles with circular holes, and horizontal positioning under a width
  change. Sketches outside the supported constraint subset (tangency, angles, external geometry)
  return "inconclusive" and never produce a warning.
- The learned intent model is trained on simulated sessions. Its numbers validate the pipeline,
  not learning outcomes. Inferred intent is shown on request only until a consented pilot provides
  real labels.
- The FreeCAD dock and HUD were verified in an offscreen GUI session. AutoCAD and QCAD carry
  telemetry and text only; the diagnostic brain does not run on them yet.
- Hints are drawn for the sketch in edit mode. A finding for another sketch is kept but not drawn.
