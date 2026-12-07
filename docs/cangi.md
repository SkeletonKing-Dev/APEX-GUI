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
- FreeCAD and AutoCAD talk to `cangi run` over TCP (127.0.0.1:8765). QCAD uses two files.

| | events out | overlay in | overlay drawn with |
|---|---|---|---|
| FreeCAD | TCP | TCP | Coin3D markers in the 3D view, toolbar button style, dock panel |
| AutoCAD | TCP | TCP | transient graphics in the drawing, palette panel |
| QCAD | JSONL file | JSON file | dock panel |

Wire format: `src/cangi/protocol.py`.

## Setup

Requires Python 3.10+ and [uv](https://docs.astral.sh/uv/). The core has no runtime dependencies.

    uv sync
    uv run pytest
    uv run cangi run --demo --echo

`--demo` shows a fixed overlay on every object change, so you can check a plugin end to end.
Without it the overlay stays empty until a real diagnoser is plugged in (see below).

Options for `cangi run`: `--host`, `--port`, `--qcad-in`, `--qcad-out`, `--guide`, `--demo`, `--echo`, `--log-level`.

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
- a red circle in the sketch where to work, drawn in sketch coordinates through the sketch placement
- Back, Next and Stop buttons. A step also advances by itself when the model's expected event
  happens (for example a sketch is created). Wrong or missing expectations never block Next.

### What the guide knows about the open model

The FreeCAD plugin reads the whole application state (`cangi_freecad/cadstate.py`): open documents,
the model tree with the key dimensions of each feature (Pad length, box size, sketch geometry and
constraint counts, named constraints, degrees of freedom), objects that fail to recompute, the
workbench, the object being edited and the selection. It sends it as

    {"op": "cad_state", "reason": "connect" | "change", "state": {...}}

- **on every connection**, so a model that was open before APEX started is known in full;
- **after changes**, at most every 0.6 s and only when something differs (document and object
  changes, selection, entering or leaving edit mode, switching workbench).

The core (`apex/guide/context.py`) keeps the latest state and a history of changes, made by comparing
each state with the previous one; repeated edits of one object, such as a drag, merge into one entry.
Every question to the model carries the model tree, the recent changes and a *starting point*: nothing
open (start with a new document), an empty document (build in it), or an existing model (work on its
objects by name and skip what already exists). The dashboard's **Guide** tab shows this text under
*What the guide knows*. AutoCAD and QCAD do not send a state yet; for them the guide sees object names
from telemetry only.

Plans are validated before use. Tool ids outside `src/apex/guide/catalog.py` and malformed regions
are dropped, and a reply that is not valid JSON is retried once. Errors such as a bad key or a rate
limit are shown in the dock.

## AutoCAD

    cd plugins/autocad
    dotnet build -p:AutoCadDir="C:\Program Files\Autodesk\AutoCAD 2025"

Start `cangi run`, then in AutoCAD run `NETLOAD` and select `bin/Debug/net8.0-windows/Cangi.AutoCad.dll`.
`CANGI_HOST` and `CANGI_PORT` are honoured.

## QCAD

1. Optionally edit `EVENTS_PATH` and `FRAMES_PATH` at the top of `plugins/qcad/telemetry.js`.
2. Run `uv run cangi run --qcad-in /tmp/cangi_qcad.jsonl --qcad-out /tmp/cangi_qcad_overlay.json`.
3. In QCAD run the script (Misc > Development > Run Script).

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
| highlight | tool (command id), subtle | toolbar button highlight (FreeCAD), panel line elsewhere |
| arrow | world [x, y, z], text | marker and label at the model position |
| region | space (sketch or world), center, radius, text | circle with a label (FreeCAD only) |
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
      autocad/                   C# project
      qcad/telemetry.js
    tests/
      cangi/unit/                no sockets or threads beyond the bus
      cangi/integration/         hub, pipeline, plugin client
      cangi/fixtures/            sample plugin output per platform

## Tests

    uv run pytest                      all
    uv run pytest tests/cangi/unit     fast
    uv run pytest -m integration       sockets and files

The full repository layout is in the top-level README. The tests never call a real model. The FreeCAD HUD (Coin3D, Qt) and the AutoCAD and QCAD plugins
are not covered by automated tests.
They need the host application. Plugin output is checked against the core normalizer using the
fixtures.

## Known limits

- The guide's ask box and region circles exist in FreeCAD only. AutoCAD and QCAD show the
  instruction text but cannot ask yet.
- Model plans can be wrong, for example a hallucinated coordinate or a skipped step. Back and Next
  always work.
- QCAD draws no markers in the drawing, only the panel.
- AutoCAD markers do not update on pan or zoom until the next frame. The tool highlight is shown as
  panel text.
- The frame file tail cannot detect a truncation to the same or a larger size.
