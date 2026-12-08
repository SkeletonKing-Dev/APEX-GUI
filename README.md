# APEX GUI

[![CI](https://github.com/SkeletonKing-Dev/APEX-GUI/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/SkeletonKing-Dev/APEX-GUI/actions/workflows/ci.yml)
[![All branches](https://github.com/SkeletonKing-Dev/APEX-GUI/actions/workflows/branches.yml/badge.svg)](https://github.com/SkeletonKing-Dev/APEX-GUI/actions/workflows/branches.yml)
[![CodeQL](https://github.com/SkeletonKing-Dev/APEX-GUI/actions/workflows/codeql.yml/badge.svg)](https://github.com/SkeletonKing-Dev/APEX-GUI/actions/workflows/codeql.yml)
[![Build report](https://img.shields.io/badge/build%20report-GitHub%20Pages-blue)](https://skeletonking-dev.github.io/APEX-GUI/)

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
**Design intent** section: choosing an intent from the dropdown applies it at once; **Auto** leaves it
to the learned model, and the dock shows the inferred intent and its confidence. It also has
**Check now** and the hint level. A current hint appears at the top of the dock with **Dismiss**.
Intent chosen in the dock or the dashboard shows in both. With `--guide`, the **Guide** section and
the dashboard's **Guide** tab show the same conversation, and either can ask or step through it. The dashboard (http://127.0.0.1:8770/) follows the sketch being edited and also has
a simulated CAD host, so the demo works without FreeCAD.

### Standalone desktop app

See the [desktop user guide](docs/desktop-user-guide.md) for first launch, lessons, chat, voice and troubleshooting.

Tagged [GitHub releases](https://github.com/SkeletonKing-Dev/APEX-GUI/releases) include the desktop builds.
On Windows x64, extract the desktop ZIP and open **APEX-GUI.exe**. On Linux x64, make the downloaded
**APEX-GUI-Linux** executable (`chmod +x APEX-GUI-Linux`) and open it. Home, Settings, and Tutorial
open with CAD closed. In **Settings**, choose the model provider and CAD connection port.
**Local** chat uses Ollama and the selected model on this computer. **Cloud** uses Cloudflare Workers AI
with the same `.env` settings as `apex run --guide` (`CANGI_LLM_API_KEY`, `CANGI_LLM_BASE_URL`,
`CANGI_LLM_MODEL`): from a file chosen in Settings, else `.env` in the current folder, the project
folder, or the APEX-GUI config folder (`~/.config/apex-gui/.env` on Linux). The app never stores the
token. With Cloud, questions and the CAD context are sent online; voice is still transcribed locally.
The desktop app starts its own APEX service, which the CAD adapter connects to on port 8765 by
default. Keep the app open for live sketch diagnostics and CAD overlays. If a separate `apex run`
is already using that port, stop it or configure the desktop app and adapter to use another port.
In **Chat**, use **Show history** to open the side panel and search, reopen or delete local conversations.
**New chat** starts a separate conversation. Reopening a saved conversation restores its messages
without reactivating tool highlights from an earlier CAD session.

The **Skill tree** has eight FreeCAD lessons and 24 practice tasks, from workspace navigation to a
parametric mounting plate. With FreeCAD and the APEX adapter connected, select a skill and click
**Start learning**. Perform each action in FreeCAD and use **Next** in the APEX dock. Select **Finish**
after the last check to save your progress and unlock dependent skills. These authored lessons run
without a model service.

Use **Profile** to set a local display name and guide experience and review your skill and task progress.

In **Settings**, users can change the workspace accent, startup page, CAD reference retrieval, and
push-to-talk shortcut. **Voice & shortcuts** downloads the **voice pack**: the Whisper worker built
as its own program (`apex-voice-linux-x64`, `apex-voice-windows-x64.exe`), published with each
release with a `.sha256` and checked before it is installed in the user's data folder
(`~/.local/share/apex-gui/voice` on Linux). It keeps the desktop download small; only voice users
fetch it. Advanced: an external Python with `faster-whisper` can be set instead. Build the pack
locally with `uv run --extra voice --group build python tools/desktop/build_voice_pack.py`.
The updated CAD dock reads the same shortcut preference. **Model tuning** controls the loopback model
endpoint, response budget, temperature, timeout, reference count and additional tools per query.
**Diagnostics** controls the backend, hint detail, cooldown and expiry after restart, and the live log
level. **HUD colors** update the FreeCAD tool and geometry colors while it is open.

To run from a checkout (PySide6 is the optional `desktop` extra; add `--extra voice` for local
Whisper):

```sh
uv sync --extra desktop
uv run apex desktop                 # --port 8766 to use another CAD port
```

To build the Linux executable, PyInstaller is in the `build` dependency group. It also needs the Qt
X11 runtime libraries; on Ubuntu, install `libegl1`, `libgl1`, `libxcb-cursor0`, `libxcb-icccm4`,
`libxcb-keysyms1`, `libxcb-shape0` and `libxkbcommon-x11-0` first.

```sh
uv run --extra desktop --group build tools/desktop/build_linux.sh   # writes dist/APEX-GUI-Linux
```

The Windows bundle is built using the Python 3.12 x64 embeddable ZIP, MinGW-w64, and the
`win_amd64` wheels for PySide6 Essentials 6.8.3 and matching shiboken6:

```sh
python tools/desktop/build_windows.py python-embed.zip windows-wheels dist/APEX-GUI-Windows-x64.zip
```

### FreeCAD workspace

Use **Workspace** in the APEX dock to open a larger window for Chat, Guide, Diagnostic brain,
Voice, Session report, Settings, How to use and Tutorial. **Back to CAD** returns to the model
and its native highlights. Press **Ctrl+K** while the workspace is focused to jump to a page.
The workspace uses the same conversation, active guide step and diagnostic state as the dock.
The tutorial explains the interface and lets you fill in a sample question before sending it.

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

Logs: APEX and the FreeCAD, AutoCAD and QCAD plugins all log in one format
(`time | LEVEL | source | message`, for example `freecad/scene` or `apex/guide`). `apex run` writes
`apex.log` and each plugin its own `<app>-plugin.log` in `~/.local/state/apex-gui/logs` (macOS
`~/Library/Logs/APEX-GUI`, Windows `%LOCALAPPDATA%\APEX-GUI\Logs`). Use
`--log-level INFO,guide=DEBUG,freecad=DEBUG` for more detail, `--log-dir PATH` or `--no-log-file`;
plugins take their level from APEX when they connect. Details in `docs/cangi.md` (Logging).

Useful `apex run` flags: `--backend freecad` (live probes in a detached FreeCAD process; slow),
`--level socratic|confirmatory`, `--no-inferred`, `--no-inferred-warnings` (by default a confident
inferred intent may warn; experimental), `--no-brain` (telemetry only), `--guide` (LLM guide, see below),
`--voice` (ask the guide by voice, see below).

### Guide and local knowledge base (RAG)

    uv run apex run --dashboard --guide            # cloud model (online), settings from .env
    uv run apex run --dashboard --guide local      # Ollama on this machine (APEX_LOCAL_LLM_MODEL, default qwen3.5:4b)

The guide turns a request into a step-by-step plan whose buttons are highlighted in FreeCAD. Before
asking the model it searches a local knowledge base (curated FreeCAD and APEX passages in
`src/apex/rag/corpus`, plus any imported FreeCAD wiki pages) and puts the best passages in the prompt;
the chat lists them as sources. The brain's view of the active sketch (hole count, current hint,
degrees of freedom) is added too, so the guide agrees with the diagnostic.

The cloud model's settings (`CANGI_LLM_API_KEY`, `CANGI_LLM_BASE_URL`, `CANGI_LLM_MODEL`, see
`.env.example`) are read from a `.env` file in the current folder or, failing that, the project
folder. Use `--env-file PATH` for a file elsewhere. Variables already set in the shell take priority.

The guide also knows the open model. The FreeCAD plugin sends the full state (documents, model tree
with dimensions, edit mode, selection, workbench) when it connects, so a model opened before APEX
started is known in full, and again after every change; APEX keeps a history of the learner's changes.
The prompt says whether to build on the existing model or start a new document. The dashboard's
**Guide** tab shows exactly what the guide is told (*What the guide knows*); `docs/cangi.md` has the
message format and `docs/evidence/cad-context-comparison.md` compares plans with and without it.

Sketches are sent with their geometry (lines, circles, arcs, the closed outline and its centroid), so
"centre" means the centre of the outline, not the sketch origin. A request changes the current sketch
(the one being edited, else the selected or last one) unless the user asks for a new sketch or none
exists.

Learner level: **Explain for** in the dock and on the dashboard (mirrored), or `--guide-level`.
*Beginner* (default) spells out every action, including switching workbench and opening the sketch;
*Intermediate* names them briefly; *Advanced* gives only tool, selection and values. When a step's
tool is not on screen, FreeCAD's workbench drop-down is highlighted and the dock says which workbench
to choose, that the sketch must be opened, or, if the toolbar is hidden, the menu path to use.
Inside a dialog (Pad, Pocket, ...) the step's field or button in the Tasks panel (Length, Reversed,
OK) is outlined; the guide sees the open panel's labels.

Buttons are named and highlighted from a list of every toolbar command of every built-in workbench with
FreeCAD's own labels (generated from FreeCAD, `tools/update_freecad_commands.py`), updated live by the
plugin with the user's own labels and toolbar buttons. Each question's prompt lists the core tools (Part
Design, Sketcher, Part) plus the 30 tools retrieved for it, RAG-style; `apex rag eval-tools` measures
it (see `docs/cangi.md`, *Which buttons the guide knows*).

| Command | What it does |
|---|---|
| `apex rag search "make the hole stay centred"` | Shows what the guide would retrieve. |
| `apex rag import-wiki` | Fetches selected FreeCAD wiki pages once (online) into `~/.local/share/apex/rag/wiki` for offline use. |
| `apex rag build` | Embeds the corpus with Ollama `nomic-embed-text` (cached in `~/.cache/apex`); only needed for `--rag-mode hybrid/vector`. |
| `apex rag eval` | MRR@3 and recall@3 for BM25, vector and hybrid retrieval on 40 learner-style questions (`--check` fails below 0.85; CI runs it). |
| `apex rag eval-tools` | Whether a wanted tool reaches the guide prompt for 32 learner questions (`--check` fails below 85% for questions needing a non-core tool; CI runs it). |

Retrieval defaults to BM25 (`--rag-mode bm25|hybrid|vector`, `--no-rag` to switch it off): on the
evaluation it scores MRR 0.863, at least as well as hybrid, without an embedding model. See
`docs/evidence/rag-eval.txt` and `docs/evidence/rag-guide-comparison.md`.

### Ask by voice in FreeCAD (push-to-talk)

1. Linux only for now: recording uses `parec` or, if that is missing, `arecord` (packages
   `pulseaudio-utils` / `alsa-utils`).
2. Install the speech extra once: `uv sync --extra voice`.
3. Start APEX with the guide and voice: `uv run apex run --dashboard --guide --voice`.
4. In FreeCAD, hold **Alt+Space** while you speak and release **Space** to ask, or hold **Hold to Ask**
   in the dock. The shortcut opens the APEX dock if it is hidden.

The microphone records only while the shortcut or button is held (at most 20 seconds) and stops if
FreeCAD loses focus. The recording goes only to APEX on this machine (voice is off when the plugin
connects to another host), Whisper transcribes it locally, and only the text is asked, exactly like a
typed question: it appears in the dock and dashboard chat and uses the knowledge base. Whisper
(model `base`, English) is downloaded once and loaded when APEX starts. If Alt+Space opens the desktop's window menu, free that
shortcut in the desktop's keyboard settings (on Cinnamon: *Activate the window menu*).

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
    uv run python -m pytest --cov      with coverage (data goes to the temp folder)
    uv run ruff check .                lint, as CI runs it

## CI/CD (GitHub Actions)

| Workflow | When | What |
|---|---|---|
| `ci.yml` | every push to any branch, pull requests, manual | lint → tests on Linux/Windows/macOS × Python 3.10/3.12 with coverage → brain gates (fixtures 8/8, intent model trains) → FreeCAD 1.1.3 job (main, PRs, tags, manual: worker tests, `apex verify`, GUI smoke test) → build wheel, sdist and plugin zip → on main, deploy the build report to GitHub Pages. `CI result` is the single required check. |
| `branches.yml` | nightly, manual | tests every branch on GitHub, including ones created before CI existed, and writes a pass/fail table per branch. |
| `release.yml` | tag `v*` | runs the full CI, then publishes a GitHub Release with Linux and Windows desktop builds, Python packages, the plugin zip and evidence. |
| `codeql.yml` | main, PRs, weekly | security scanning of Python, the dashboard JavaScript and the workflows. |

Dependabot keeps the actions and dev tools current. `main` is protected: changes land through pull
requests once `CI result` passes. Make a release with `git tag v0.3.0 && git push origin v0.3.0`.

## Known limits

- Rule 1 only: axis-aligned rectangles with circular holes, and horizontal positioning under a width
  change. Sketches outside the supported constraint subset (tangency, angles, external geometry)
  return "inconclusive" and never produce a warning.
- The learned intent model is trained on simulated sessions. Its numbers validate the pipeline,
  not learning outcomes. A confident inferred intent may raise a warning (experimental, team
  decision of 2026-12-04, a deviation from the plan's declared-only release); `--no-inferred-warnings`
  or the dashboard's *may warn* switch restores the plan's behaviour.
- The guide's CAD context covers FreeCAD, QCAD and AutoCAD, describes the active document (at most 60
  objects) and keeps the last 40 changes; the plugin reads the state on the GUI thread, which is
  quick for learner-sized models but grows with the number of objects.
- The FreeCAD dock and HUD and the QCAD dock were verified in offscreen GUI sessions. The AutoCAD
  palette is checked in a real AutoCAD by `tools/autocad_smoke.py` (Windows, not in CI) and, for AutoCAD
  2027 for Mac (`plugins/autocad-mac`), by `tools/autocad_mac_smoke.py` (not in CI). On the Mac the step's
  command is marked in the menu bar but rarely on the Tool Sets palette, and voice needs AutoCAD to be
  allowed the microphone. The diagnostic brain runs on FreeCAD only.
- The retrieval questions and the curated corpus are written by the team, so the retrieval scores
  come from a development set. A small local model still makes mistakes with RAG on (see
  `docs/evidence/rag-guide-comparison.md`, prompt 3), and on a 4 GB GPU a plan takes 1 to 2 minutes.
- Hints are drawn for the sketch in edit mode. A finding for another sketch is kept but not drawn.
