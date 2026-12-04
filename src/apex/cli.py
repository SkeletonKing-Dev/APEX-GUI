import argparse
import importlib.util
import logging
import os
import signal
import sys
import threading

from .app import ApexApp

log = logging.getLogger("apex")


def _chat_client():
    from .guide import LLMConfig, LLMError, OpenAICompatClient
    try:
        config = LLMConfig.from_env()
    except LLMError as exc:
        sys.exit("error: %s" % exc)
    log.info("guide enabled, model %s (sends requests to %s)", config.model, config.base_url)
    return OpenAICompatClient(config)


def _wait_for_signal() -> None:
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    stop.wait()


def brain_config(args):
    from .brain.policy import PolicyConfig
    from .brain.service import ServiceConfig
    return ServiceConfig(backend=args.backend, feedback_level=args.level,
                         policy=PolicyConfig(allow_inferred_warnings=getattr(args, "allow_inferred_warnings", False)))


def _run(args) -> None:
    transcribe = None
    if args.voice:
        if not args.guide or args.host not in ("127.0.0.1", "localhost"):
            sys.exit("error: --voice requires --guide and a loopback host")
        if importlib.util.find_spec("faster_whisper") is None:
            sys.exit("error: install the voice extra with uv sync --extra voice")
        from .guide.voice import WhisperTranscriber
        transcribe = WhisperTranscriber(os.getenv("CANGI_WHISPER_MODEL") or "base",
                                        os.getenv("CANGI_WHISPER_LANGUAGE") or "")
    app = ApexApp(
        host=args.host, port=args.port, qcad_in=args.qcad_in, qcad_out=args.qcad_out,
        chat=_chat_client() if args.guide else None, demo=args.demo,
        on_event=(lambda e: print(e.to_json(), flush=True)) if args.echo else None,
        brain=not args.no_brain, brain_config=brain_config(args), record=args.record,
        inferrer=None if args.no_brain else load_inferrer(args),
        dashboard_port=args.dashboard_port if args.dashboard else None,
        transcribe=transcribe)
    if app.brain and args.exercise:
        from .brain import exercises
        decl = app.brain.declare(exercises.load(args.exercise))
        log.info("exercise %s: holes should %s", decl.exercise or args.exercise, decl.relation)
    app.start()
    host, port = app.hub_address
    log.info("plugins connect to %s:%d%s", host, port, "" if app.brain else " (brain off)")
    if args.record:
        log.info("recording inputs and decisions to %s", args.record)
    if app.dashboard:
        log.info("dashboard at %s", app.dashboard.url)
        if args.open:
            import webbrowser
            webbrowser.open(app.dashboard.url)
    _wait_for_signal()
    app.stop()


def _train_intent(args) -> int:
    from pathlib import Path
    from .brain.intent.train import DEFAULT_ARTIFACT, save, summary, train
    artifact = train(args.participants, args.sessions, args.seed, args.iterations)
    path = save(artifact, args.out or DEFAULT_ARTIFACT)
    text = summary(artifact)
    print(text)
    print("\nartifact: %s" % path)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(text + "\n")
        print("report: %s" % args.report)
    return 0


def load_inferrer(args):
    if getattr(args, "no_inferred", False):
        return None
    from .brain.intent.learned import LearnedInferrer
    inferrer = LearnedInferrer.load(variant=getattr(args, "intent_variant", "temporal"))
    if inferrer is None:
        log.info("no trained intent model found; run `apex train-intent` (declared intent still works)")
    else:
        log.info("learned intent %s (%s), shown on request only%s", inferrer.version, inferrer.variant,
                 "; inferred warnings ENABLED" if getattr(args, "allow_inferred_warnings", False) else "")
    return inferrer


def _replay(args) -> int:
    from .brain.replay import read, replay
    result = replay(read(args.recording))
    print("%d recorded decisions, %d replayed, %d stale results were dropped live" % (
        len(result["recorded"]), len(result["replayed"]), result["stale_recorded"]))
    for key in result["missing"]:
        print("NOT REPRODUCED: %s" % (key,))
    print("reproducible" if result["match"] else "NOT reproducible")
    return 0 if result["match"] else 1


INTENTS = {"centered": "centered_between_sides", "centred": "centered_between_sides",
           "fixed-left": "fixed_offset_from_left", "fixed-right": "fixed_offset_from_right",
           "free": "free_position", "unknown": "unknown"}


def parse_intent(text: str):
    """centered | fixed-left:40 | fixed-right:30 | free | unknown"""
    from .brain.intent.declared import TaskDeclaration
    name, _, dist = text.partition(":")
    if name not in INTENTS:
        raise argparse.ArgumentTypeError("intent must be one of %s" % ", ".join(INTENTS))
    return TaskDeclaration(INTENTS[name], distance_mm=float(dist) if dist else None, source="learner")


def _check(args) -> int:
    import json
    from .brain import exercises
    from .brain.check import check_snapshot, format_report
    from .brain.contracts import ContractError, SketchSnapshot
    from .brain.fixtures import BY_ID
    decl = None
    if args.fixture:
        fx = BY_ID.get(args.fixture)
        if fx is None:
            sys.exit("unknown fixture %r (choose from %s)" % (args.fixture, ", ".join(BY_ID)))
        snap, decl = fx.snapshot(), fx.declaration()
    else:
        try:
            raw = json.loads(open(args.snapshot).read())
            snap = SketchSnapshot.from_dict(raw.get("snapshot", raw) if isinstance(raw, dict) else raw)
        except (OSError, ValueError, ContractError) as exc:
            print("invalid snapshot: %s" % exc, file=sys.stderr)
            return 2
    if args.exercise:
        decl = exercises.load(args.exercise)
    if args.intent:
        decl = args.intent
    if decl is not None and args.trial_width:
        decl.trial_width_mm = args.trial_width
    report = check_snapshot(snap, decl, args.backend, args.level, on_request=args.on_request)
    print(json.dumps(report, indent=1) if args.json else format_report(report))
    return 0


def _fixtures(args) -> int:
    from .brain.check import run_fixtures
    rows = run_fixtures(args.backend)
    width = max(len(r["fixture"]["id"]) for r in rows)
    for r in rows:
        fx = r["fixture"]
        print("%s  %-*s  outcome=%-18s auto=%-7s on_request=%-15s" % (
            "PASS" if r["pass"] else "FAIL", width, fx["id"], r["outcome"], r["auto"]["action"],
            r["on_request"]["action"]))
    failed = sum(not r["pass"] for r in rows)
    print("%d/%d fixtures pass (%s backend)" % (len(rows) - failed, len(rows), args.backend))
    return 1 if failed else 0


def _verify(args) -> int:
    """Cross-check the analytic probe against FreeCAD on every demo fixture (plan step 3)."""
    from .brain.check import fixture_row
    from .brain.fixtures import DEMO_FIXTURES
    from .hosts.freecad.runner import find_freecadcmd
    if not find_freecadcmd():
        print("FreeCAD not found; set APEX_FREECAD to freecadcmd or a FreeCAD AppImage", file=sys.stderr)
        return 2
    bad = 0
    for fx in DEMO_FIXTURES:
        a, f = fixture_row(fx, "analytic"), fixture_row(fx, "freecad")
        ea, ef = a["diagnosis"]["evaluations"], f["diagnosis"]["evaluations"]
        ra = ea[0]["result"] if ea and ea[0]["result"] else None
        rf = ef[0]["result"] if ef and ef[0]["result"] else None
        same = (ra is None) == (rf is None)
        detail = "no probe"
        if ra and rf:
            same = ra["outcome"] == rf["outcome"] and (
                not ra["after"] or abs(ra["after"]["x_center"] - rf["after"]["x_center"]) <= 1e-6)
            detail = "analytic %s x=%s (%.1f ms) | FreeCAD %s %s x=%s (%.0f ms)" % (
                ra["outcome"], ra["after"].get("x_center"), ra["elapsed_s"] * 1000,
                rf["backend_version"], rf["outcome"], rf["after"].get("x_center"), rf["elapsed_s"] * 1000)
        bad += not same
        print("%s  %-20s %s" % ("AGREE" if same else "DIFFER", fx.id, detail))
    print("%d/%d fixtures agree" % (len(DEMO_FIXTURES) - bad, len(DEMO_FIXTURES)))
    return 1 if bad else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="apex", description="APEX GUI: on-device CAD tutor")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run the tutor: telemetry hub, brain and optional features")
    r.add_argument("--host", default="127.0.0.1")
    r.add_argument("--port", type=int, default=8765)
    r.add_argument("--qcad-in", help="JSONL file written by the QCAD plugin")
    r.add_argument("--qcad-out", help="frame file read by the QCAD plugin")
    r.add_argument("--guide", action="store_true",
                   help="enable the LLM guide (needs a configured model endpoint)")
    r.add_argument("--voice", action="store_true", help="enable local Whisper capture for the FreeCAD guide")
    r.add_argument("--demo", action="store_true", help="cangi's fixed demo overlay on every change")
    r.add_argument("--echo", action="store_true", help="print normalized events")
    r.add_argument("--no-brain", action="store_true", help="telemetry only, no diagnostics")
    r.add_argument("--exercise", help="declare an exercise at start (name or JSON file)")
    r.add_argument("--backend", choices=["analytic", "freecad"], default="analytic",
                   help="probe backend for live checks (freecad is slow; use it for verification)")
    r.add_argument("--level", choices=["instructional", "socratic", "confirmatory"],
                   default="instructional", help="hint detail")
    r.add_argument("--record", help="append inputs and decisions to this JSONL file (opt-in replay)")
    r.add_argument("--dashboard", action="store_true", help="serve the local presentation dashboard")
    r.add_argument("--dashboard-port", type=int, default=8770)
    r.add_argument("--open", action="store_true", help="open the dashboard in a browser")
    r.add_argument("--no-inferred", action="store_true", help="do not load the learned intent model")
    r.add_argument("--intent-variant", choices=["temporal", "static"], default="temporal")
    r.add_argument("--allow-inferred-warnings", action="store_true",
                   help="EXPERIMENTAL: let calibrated inferred intent raise warnings (off by default)")
    r.add_argument("--log-level", default="INFO")
    r.set_defaults(func=_run)

    c = sub.add_parser("check", help="check one recorded snapshot (or a demo fixture) without CAD")
    src = c.add_mutually_exclusive_group(required=True)
    src.add_argument("snapshot", nargs="?", help="snapshot JSON (apex.sketch/1, or a plugin snapshot message)")
    src.add_argument("--fixture", help="a built-in demo fixture id")
    c.add_argument("--intent", type=parse_intent, help="centered | fixed-left:40 | fixed-right:30 | free | unknown")
    c.add_argument("--exercise", help="exercise name or JSON file (see src/apex/brain/exercises)")
    c.add_argument("--trial-width", type=float, help="width to test, mm")
    c.add_argument("--backend", choices=["analytic", "freecad"], default="analytic")
    c.add_argument("--level", choices=["instructional", "socratic", "confirmatory"], default="instructional")
    c.add_argument("--on-request", action="store_true", help="evaluate as a user-requested check")
    c.add_argument("--json", action="store_true", help="print the full structured result")
    c.set_defaults(func=_check)

    f = sub.add_parser("fixtures", help="run the first-demo fixtures and report pass/fail")
    f.add_argument("--backend", choices=["analytic", "freecad"], default="analytic")
    f.set_defaults(func=_fixtures)

    v = sub.add_parser("verify", help="cross-check analytic probe results against FreeCAD")
    v.set_defaults(func=_verify)

    t = sub.add_parser("train-intent", help="train and evaluate the learned intent model (synthetic data)")
    t.add_argument("--participants", type=int, default=60)
    t.add_argument("--sessions", type=int, default=10, help="sessions per participant")
    t.add_argument("--seed", type=int, default=7)
    t.add_argument("--iterations", type=int, default=300)
    t.add_argument("--out", help="artifact path (default: the packaged model)")
    t.add_argument("--report", help="also write the text report here")
    t.set_defaults(func=_train_intent)

    rp = sub.add_parser("replay", help="replay a recording and check its decisions reproduce")
    rp.add_argument("recording")
    rp.set_defaults(func=_replay)
    return p


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=getattr(args, "log_level", "INFO"),
                        format="%(levelname)s %(name)s: %(message)s")
    code = args.func(args)
    if code:
        sys.exit(code)
