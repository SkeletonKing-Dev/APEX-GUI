# cangi: telemetry and overlay module

cangi carries events from CAD plugins into one shared schema and draws overlay frames back inside
the CAD application. It knows nothing about diagnosis; APEX features attach through
`Pipeline.add_message_handler` and `Pipeline.add_event_listener` (see `src/apex/app.py`).
## How it works

    CAD plugin  --events-->  cangi (bus, diagnoser, walkthrough)  --overlay frames-->  CAD plugin

- Each plugin is thin. It reports raw events and draws whatever overlay frame it is sent.
- The Python side normalizes events, decides what to show, and sends the full list of active steps.
- Overlays use each application's own facilities, not a separate window, so they stay on top and
  follow the application.
- All three plugins talk to `cangi run` over TCP (127.0.0.1:8765, `CANGI_HOST`/`CANGI_PORT`).
  The core still accepts the older QCAD file pair (`--qcad-in`, `--qcad-out`) for other scripts.

| | events out | overlay in | overlay drawn with |
|---|---|---|---|
| FreeCAD | TCP | TCP | Coin3D markers in the 3D view, toolbar button style, dock panel |
| AutoCAD | TCP | TCP | ribbon highlight, transient graphics in the drawing, APEX palette |
| QCAD | TCP | TCP | dock panel |

Wire format: `src/cangi/protocol.py`.

## Setup

Requires Python 3.10+ and [uv](https://docs.astral.sh/uv/). The core has no runtime dependencies.

    uv sync
    uv run pytest
    uv run cangi run --demo --echo

`--demo` shows a fixed overlay on every object change, so you can check a plugin end to end.
Without it the overlay stays empty until a real diagnoser is plugged in (see below).

Options for `cangi run`: `--host`, `--port`, `--qcad-in`, `--qcad-out`, `--demo`, `--echo`, and the
logging options below.

## Logging

APEX and the three plugins write one log format, so a session can be read in one place:

    2026-12-07 16:42:10.123 | ERROR | freecad/scene    | scene overlay failed
        Traceback (most recent call last): ...

The columns are time, level (DEBUG, INFO, WARN, ERROR) and source: `apex/<module>` for the core
(for example `apex/guide`, `apex/hub`) and `freecad/...`, `autocad/...`, `qcad/...` for the plugins.

| where | what |
|---|---|
| APEX terminal | everything at or above the level, time only, level coloured on a terminal |
| `apex.log` | the same with the date (written by `run` only) |
| `freecad-plugin.log`, `autocad-plugin.log`, `qcad-plugin.log` | each plugin's own lines, written even when APEX is not running |
| inside the CAD app | FreeCAD: Report view; QCAD: the terminal QCAD was started from; AutoCAD: command line (WARN and ERROR) |

Plugin lines also reach APEX while connected, so the APEX terminal and `apex.log` hold all sources.

Log folder (rotated at 1 MB, 3 old copies kept):

| OS | folder |
|---|---|
| Linux | `~/.local/state/apex-gui/logs` (`$XDG_STATE_HOME/apex-gui/logs`) |
| macOS | `~/Library/Logs/APEX-GUI` |
| Windows | `%LOCALAPPDATA%\APEX-GUI\Logs` |

Options (for `apex run` and `cangi run`):

- `--log-level SPEC`: a level, optionally per source, for example `INFO,guide=DEBUG,freecad=DEBUG`.
  Keys are core modules (`guide`, `hub`, `brain`, ...), `apex` (the whole core), a plugin
  (`freecad`, `autocad`, `qcad`) or `plugins` (all three). Plugins receive their level when they
  connect.
- `--log-dir PATH`: another folder. `--no-log-file`: terminal only.
- `APEX_LOG_LEVEL` and `APEX_LOG_DIR` set the same from the environment. A plugin started with
  `APEX_LOG_LEVEL` set keeps that level instead of the one APEX sends.

## FreeCAD

Copy or symlink `plugins/freecad/Cangi` into the FreeCAD user Mod directory, then restart FreeCAD.

    # Linux
    mkdir -p ~/.local/share/FreeCAD/v1-1/Mod/
    ln -s "$PWD/plugins/freecad/Cangi" ~/.local/share/FreeCAD/v1-1/Mod/Cangi

    # Mac
    ln -s "$PWD/plugins/freecad/Cangi" "$HOME/Library/Application Support/FreeCAD/Mod/Cangi"

Note: you can find the exact path by typing `App.getUserAppDataDir()` in the FreeCAD Python console.

The plugin starts with the GUI. It reads `CANGI_HOST` and `CANGI_PORT` (default 127.0.0.1:8765).
Set `CANGI_AUTOSTART=0` to start it manually from the Python console:

    import cangi_freecad
    cangi_freecad.start()
    cangi_freecad.stop()

The plugin uses only the standard library and FreeCAD's own Qt and pivy. It does not need the cangi package installed in FreeCAD.

## Guide (LLM, temporary)

Lives in `src/apex/guide/`, off by default, online (do not use it in the offline diagnostic demo).
Temporary stand-in for the analysis engine. The user asks in plain language, the model returns a
step-by-step plan, and cangi walks the user through it inside FreeCAD.

1. Get an API key. The defaults target Groq's OpenAI-compatible endpoint with `openai/gpt-oss-20b`.
   Any OpenAI-compatible service works by changing the variables below.
2. Copy `.env.example` to `.env` and fill it in:

       CANGI_LLM_API_KEY=...
       CANGI_LLM_BASE_URL=https://api.groq.com/openai/v1
       CANGI_LLM_MODEL=openai/gpt-oss-20b

3. Start the server with the guide enabled:

       uv run apex run --guide          # reads .env from the current or the project folder

4. In FreeCAD use the **Guide** section of the **APEX** dock on the right: type a request such as
   `help me model a cube` and press Enter. Or ask from the dashboard's **Guide** tab
   (`apex run --guide --dashboard`).

The conversation is mirrored. The core keeps one chat state (prompts, plans, current step, status)
and publishes it after every change: to the plugins as a `chat` overlay step and to the dashboard
as a `chat` event. Ask, Next, Back, Stop, Clear, or clicking a step to jump to it, work from
either side and show on both. Guide messages are
`{"op": "guide", "action": "ask" | "next" | "back" | "stop" | "clear" | "goto", "text"?, "index"?}`.

Each step shows:

- the conversation with the plan's steps (done, current, to do) and the current instruction in the dock
- a yellow outline on the toolbar button to use (only when that button is on screen, so switch to
  the right workbench first)
- a yellow outline on the field or button to use in an open task panel (Pad Length, Reversed, OK,
  ...). A step names it in its `panel` field; it is found by its visible label (exact, then prefix,
  then contains), together with the input next to the label, and shown once the dialog opens. If it
  cannot be found the dock says what to look for
- a red circle in the sketch where to work, drawn in sketch coordinates through the sketch placement
- Back, Next and Stop buttons. A step also advances by itself when the model's expected event
  happens (for example a sketch is created). Wrong or missing expectations never block Next. One action finishes at most one
  step: the burst of events it causes (a rectangle sends 4 lines and their constraints) does not
  also finish the steps after it (`SETTLE_NS` in `apex/guide/session.py`).

### What the guide knows about the open model

The FreeCAD plugin reads the whole application state (`cangi_freecad/cadstate.py`): open documents,
the model tree with the key dimensions of each feature (Pad length, box size, sketch geometry and
constraint counts, named constraints, degrees of freedom), objects that fail to recompute, the
workbench, the object being edited, the selection and, while a dialog is open, the fields and buttons of
the task panel (`task_panel`: title and labels), so the plan can name them. It sends it as

    {"op": "cad_state", "reason": "connect" | "change", "state": {...}}

- **on every connection**, so a model that was open before APEX started is known in full;
- **after changes**, at most every 0.6 s and only when something differs (document and object
  changes, selection, entering or leaving edit mode, switching workbench).

The core (`apex/guide/context.py`) keeps the latest state and a history of changes, made by comparing
each state with the previous one; repeated edits of one object, such as a drag, merge into one entry.
Every question to the model carries the model tree, the recent changes and a *starting point*: nothing
open (start with a new document), an empty document (build in it), or an existing model (work on its
objects by name and skip what already exists). The dashboard's **Guide** tab shows this text under
*What the guide knows*. The QCAD and AutoCAD plugins send the same message with their drawings (entities
with their geometry, layers, units, the running tool or command, the selection; AutoCAD also the drafting
modes such as Object Snap and Ortho). A plugin that sends no state leaves the guide with object names from
telemetry only.

### Which buttons the guide knows

**The full list.** `uv run python tools/update_freecad_commands.py` opens every built-in workbench (and a
sketch) in a throwaway FreeCAD and writes every toolbar command, with FreeCAD's own label, tooltip,
toolbar and workbenches, to `src/apex/guide/data/freecad_commands.json` (FreeCAD 1.1.3: 574 commands in
19 workbenches, including drop-down entries such as Triangle). Rerun it after a FreeCAD upgrade.

**Live list from the plugin** (`cangi_freecad/commands.py`), sent on connect and again when it grows
(workbench switch, sketch opened):

    {"op": "cad_commands", "version": "1.1.3", "labels": {id: label}, "toolbar": {id: [label, toolbar]}}

It never switches the user's workbench: labels come from FreeCAD's command registry, toolbars from the
layout of every loaded workbench (hidden toolbars too) and from the toolbars on screen (addons, custom
toolbars). The user's labels win and their extra buttons are added; base commands it does not mention
stay (FreeCAD registers some only once their workbench was opened). Any application's plugin can send
`cad_commands`; one without a generated list works from the live list alone.

**What one question's prompt lists** (`apex/guide/toolsearch.py`), like the knowledge base retrieves
passages:

- the core tools always: Part Design, Sketcher, Part, general commands and `Std_Workbench` (the
  workbench drop-down, which the plugin outlines);
- up to `DEFAULT_TOOLS` (30) more for the question: first the tools the retrieved knowledge passages
  name, then BM25 over each tool's label, tooltip, workbench and toolbar, with the question expanded
  by a small synonym list ("hole" -> pocket, hole) and the current workbench;
- the names of all workbenches.

A real command the model uses although it was not listed is still accepted. `apex rag eval-tools`
measures whether a wanted tool reaches the prompt for team-written questions (`src/apex/guide/eval/
tool_queries.json`); CI requires 85% for questions that need a non-core tool
(`docs/evidence/tool-retrieval.txt`). The dashboard's *What the guide knows* card lists the tools
retrieved for the last question, and `--log-level INFO,guide=DEBUG` logs them with the reason.

Plans are validated before use. Tool ids outside the merged list and malformed regions are dropped,
and a reply that is not valid JSON is retried once. A plan shorter than the level expects (basic 3,
intermediate 2 steps) is asked for once more. Errors such as a bad key or a rate limit are shown in
the dock.

## AutoCAD

AutoCAD 2025 or later (.NET 8), on Windows. Build with the .NET 8 SDK:

    cd plugins/autocad
    dotnet build -p:AutoCadDir="C:\Program Files\Autodesk\AutoCAD 2025"

`AutoCadDir` is the AutoCAD to build against (default AutoCAD 2025); when it holds no AutoCAD, the build
uses Autodesk's `AutoCAD.NET` reference package instead.

1. Start `apex run` (or `apex desktop`).
2. In AutoCAD run `NETLOAD` and select `bin/Debug/net8.0-windows/Cangi.AutoCad.dll`. To load it at every
   start, add it to the Startup Suite (`APPLOAD` > Contents).
3. The plugin connects to `CANGI_HOST`/`CANGI_PORT` (default 127.0.0.1:8765), queues events while APEX is
   down and reconnects every second. It logs to `autocad-plugin.log`, to the debugger output and, for
   warnings and errors, to the command line.

On connect the plugin sends the ribbon's commands (`cad_commands`: each button's command, label and
place, such as `RECTANG`, Rectangle, Home > Draw) and the open drawings with their objects, layers,
units, running command, drafting modes and selection (`cad_state`, again after each change and when the
drawing, command, selection or modes change). Drawing objects become `ObjectAppended`, `ObjectModified`,
`ObjectErased` and `ObjectUnerased` events (an unerase is an undone erase or a redone draw), so plan
steps can complete on `object_created` and `object_deleted`. The **APEX palette** (command `APEX` opens
it) has the guide: an ask box, the conversation (shared with the dashboard and the desktop app), the
current step with where to find its command (*Tool: Rectangle. Where: Home tab > Draw panel, or type
REC*; aliases from `acad.pgp`), and Back / Next / Stop / Clear. The step's ribbon button and its drop-down
get AutoCAD's highlight marker, its panel's title bar turns amber (the FreeCAD and QCAD tool colour) and
its tab is marked when another tab is open (the user's tab is not switched); an area the step points at
is circled in blue in the drawing, at drawing coordinates, with its label. Highlights and markers are
removed on Clear, when the step changes and when APEX disconnects.

**Voice** (push-to-talk, as in FreeCAD): hold **Hold to Ask** in the palette, or the voice shortcut
(Alt+Space, or the one set in the APEX app's Voice settings) anywhere in AutoCAD, while you speak and
release to ask. At most 20 s; recorded with `apex-record.exe` (built with the APEX desktop app; found
through `APEX_RECORDER`, next to `Cangi.AutoCad.dll` or on `PATH`), sent only to APEX on this computer
for transcription, and not stored. APEX needs voice on (`apex run --guide --voice` or the desktop app).

Commands: `APEX` opens the palette, `APEXASK` asks from the command line, `APEXGUIDE` is Next / Back /
Stop / Clear from the command line, `APEXVOICE` is Hold to Ask from the command line (Start, then Send
or Cancel), `APEXCOMMANDS` writes the ribbon's commands for
`tools/update_autocad_commands.py` (which refreshes the guide's AutoCAD command list, see its docstring).

`dotnet test plugins/autocad/tests` runs the plugin's tests that need no AutoCAD (any OS).
`uv run python tools/autocad_smoke.py` runs the plugin in a real AutoCAD against a stand-in APEX and checks
the command list, the drawing state, the events, the question from the dock, what the dock shows, the
ribbon highlight, the circled area and Hold to Ask (with a stand-in recorder); it
opens an AutoCAD window for about a minute. The test suite runs it on Windows with `APEX_AUTOCAD_SMOKE=1`.

## AutoCAD for Mac

AutoCAD 2027 for Mac (Apple silicon). It cannot load .NET plugins, so `plugins/autocad-mac` is a native
ObjectARX plugin (Objective-C++) that sends and receives the same messages as the Windows plugin. Build it
with Xcode and the ObjectARX 2027 for Mac SDK:

    bash plugins/autocad-mac/build.sh

The script finds the SDK in `/Library/Developer/Autodesk/ObjectARX 2027`, AutoCAD in
`/Applications/Autodesk/AutoCAD 2027`, and Xcode in `/Applications` or `~/Downloads` (`OBJECTARX_SDK`,
`AUTOCAD_APP` and `DEVELOPER_DIR` override them). It writes `plugins/autocad-mac/build/ApexAutoCAD.bundle`.

1. Start `apex run` (or `apex desktop`).
2. In AutoCAD run `APPLOAD` and choose `ApexAutoCAD.bundle` (not `NETLOAD`). AutoCAD asks once whether to
   load a plugin from outside its trusted folders; answer that yourself. To load it at every start, add it
   to the Startup Suite in `APPLOAD`.
3. The plugin connects to `CANGI_HOST`/`CANGI_PORT` (default 127.0.0.1:8765) on its own thread, queues
   events while APEX is down and reconnects every second. It logs to `autocad-plugin.log` in
   `~/Library/Logs/APEX-GUI` (or `APEX_LOG_DIR`) and, for warnings and errors, to the command line.

AutoCAD for Mac has no ribbon. Its commands are on the **Tool Sets** palette (a tool set and a group, such
as Drafting > Draw) and in the menu bar, so the plugin reads both from AutoCAD's own CUI files and sends
them as `cad_commands` with the version *AutoCAD 2027 for Mac*. APEX then words the guide for the Mac: the
model is told about the Tool Sets palette and the menus instead of the ribbon, and the palette shows where
to find each step's command: *Tool: Rectangle. Where: Tool Sets > Drafting > Draw (Polygonal drop-down), or
Draw menu > Rectangle, or type REC*. The step's command is marked in the menu bar (an amber "▶" on its menu
item, put back on Clear). AutoCAD draws its Tool Sets buttons itself, without separate controls, so the
plugin outlines a Tool Sets button only when it can find one. The circled area in the drawing, the APEX
palette (command `APEX`), the events, `cad_state` and the commands `APEXASK`, `APEXGUIDE`, `APEXVOICE`,
`APEXCOMMANDS` (writes `autocad-mac-commands.json` next to the log) and `APEXDOCKSTATE` work as on
Windows.

**Voice**: Hold to Ask, or the voice shortcut (Option+Space, or the one set in the APEX app's Voice
settings: Qt's Ctrl is Command and Meta is Control on a Mac), records with `apex-record` (found through
`APEX_RECORDER`, next to the bundle, on `PATH` or in the APEX app). macOS asks whether AutoCAD may use the
microphone the first time; AutoCAD itself declares no microphone use, so macOS may refuse it, and voice
then does not work in AutoCAD. Typing in the palette's ask box always works.

`bash plugins/autocad-mac/build.sh test` runs the plugin's tests that need no AutoCAD, including the
Tool Sets and menu layout of the installed AutoCAD. `uv run python tools/autocad_mac_smoke.py` runs the
plugin in a real AutoCAD 2027 for Mac against a stand-in APEX on port 8765 (stop APEX first): it builds the
plugin, prints one line to type at AutoCAD's command line (AutoCAD for Mac has no start-up script switch),
and checks the same things as the Windows smoke test, with the Mac's Tool Sets and Draw menu. The test
suite runs it on macOS with `APEX_AUTOCAD_SMOKE=1`.

## QCAD

1. Start `apex run` (or `apex desktop`).
2. In QCAD run `plugins/qcad/telemetry.js` (Misc > Development > Run Script), or start QCAD with
   `qcad -exec plugins/qcad/telemetry.js` (not `-autostart`, which replaces QCAD's own start-up).
3. The script connects to `CANGI_HOST`/`CANGI_PORT` (default 127.0.0.1:8765), queues events while
   APEX is down and reconnects every second. Its log lines are printed to the terminal QCAD was
   started from and written to `qcad-plugin.log`. Tested with QCAD Community Edition 3.32.6.

On connect the plugin sends QCAD's tool list (`cad_commands`) and the open drawings with their
entities, layers, active tool and selection (`cad_state`, again after each change). Each transaction
becomes `entityCreated`, `transactionUpdated` or `entityDeleted` events. The **APEX dock** on the
right has the guide: an ask box, the conversation (shared with the dashboard and the desktop app),
the current step with where to find its tool, and Back / Next / Stop / Clear. The step's tool is
outlined in amber on the CAD toolbar (with the group button that opens it) and on any visible toolbar,
and an area the step points at is circled in blue in the drawing, at drawing coordinates.

**Voice** (push-to-talk, as in FreeCAD): hold **Hold to Ask** in the dock while you speak and release to
ask, or press the voice shortcut (Alt+Space, or the one set in the APEX app's Voice settings) to start
and press it again to ask; QCAD scripts cannot see a key being released. At most 20 s; recorded with
`parec` or `arecord` (`apex-record.exe` on Windows), sent only to APEX on this computer for
transcription, and not stored. APEX needs voice on (`apex run --guide --voice` or the desktop app).

`uv run python tools/qcad_smoke.py` runs the plugin in a real QCAD (offscreen) against a stand-in
APEX and checks all of this; the test suite runs it when `qcad` is on PATH.
`uv run python tools/update_qcad_commands.py` regenerates the guide's QCAD tool list.

## Plugging in a diagnoser

The APEX brain does not use this slot: it attaches as a message handler and publishes its own
scoped `diag:` steps (`src/apex/app.py`). The slot remains for simple experiments.

`Pipeline` takes a `diagnoser(event) -> Diagnosis | None`. `cangi.demo.demo_diagnoser` is a stand-in.

    from cangi.app import Pipeline
    pipeline = Pipeline(diagnoser=my_diagnoser)
    pipeline.start()

Step kinds a diagnosis can produce:

| kind | payload | drawn as |
|---|---|---|
| highlight | tool (command id), subtle | toolbar button highlight (FreeCAD, QCAD), ribbon highlight (AutoCAD) |
| arrow | world [x, y, z], text | marker and label at the model position |
| region | space (sketch or world), center, radius, text | circle with a label (FreeCAD; world regions in QCAD and AutoCAD) |
| field | label | outline on the task panel field or button with that label (FreeCAD only) |
| panel | lines | text panel |

## Layout

    src/cangi/
      schema.py, normalize.py    shared event schema, raw event to schema
      bus.py                     bounded queue, worker thread, latency stats
      hub.py                     TCP endpoint: events in, frames out
      files.py                   JSONL tail and atomic frame file (QCAD)
      walkthrough.py             steps, expiry, diagnosis rules
      presenter.py, protocol.py  steps to overlay frames
      app.py, demo.py, cli.py    pipeline wiring (message/event hooks), demo diagnoser, `cangi` command
      bench.py                   `cangi bench`
    plugins/
      freecad/Cangi/             FreeCAD Mod: client, observers, snapshot adapter, watcher, plan,
                                 scene, toolbar, panel (hint, design intent, guide chat), intent and
                                 chatview (pure logic for the dock), style, hud
      autocad/                   C# project: link, log, plugin (events, commands), cad state, ribbon
                                 (command list, where a command is), dock and chat view, hud, voice;
                                 tests/
      qcad/telemetry.js
    tests/
      cangi/unit/                no sockets or threads beyond the bus
      cangi/integration/         hub, pipeline, plugin client
      cangi/fixtures/            sample plugin output per platform

## Tests

    uv run pytest                      all
    uv run pytest tests/cangi/unit     fast
    uv run pytest -m integration       sockets and files

The full repository layout is in the top-level README. The tests never call a real model. The FreeCAD HUD
(Coin3D, Qt) and the AutoCAD and QCAD plugins need the host application: `tools/qcad_smoke.py` and
`tools/autocad_smoke.py` run them against a stand-in APEX, and the AutoCAD plugin's messages are run
through the real core by a stand-in in `tests/apex/test_autocad_plugin.py`. Plugin output is checked
against the core normalizer using the fixtures.

## Known limits

- Model plans can be wrong, for example a hallucinated coordinate or a skipped step. Back and Next
  always work.
- QCAD draws no markers in the drawing, only the panel.
- AutoCAD markers are sized when the step is shown and do not follow a later zoom until the next frame.
  A ribbon button that is hidden (a collapsed panel, a tab turned off) is marked but not visible; the
  palette still says where to find it and what to type.
- The frame file tail cannot detect a truncation to the same or a larger size.
