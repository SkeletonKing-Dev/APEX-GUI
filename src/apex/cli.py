import argparse
import logging
import signal
import sys
import threading
from pathlib import Path

from cangi.logs import add_log_options, configure_logging

from .app import ApexApp

log = logging.getLogger("apex")


def _chat_client(kind: str, env_file=None):
    """kind: "cloud" (OpenAI-compatible service from .env) or "local" (Ollama on this machine).
    env_file: a .env chosen by the user; otherwise the default locations (see apex.envfile)."""
    from . import envfile
    from .guide import LLMConfig, LLMError, OpenAICompatClient
    if env_file:
        path = Path(env_file).expanduser()
        if not path.is_file():
            sys.exit("error: --env-file %s: no such file" % path)
        found = envfile.load([path])
    else:
        found = envfile.load()
    if found:
        log.info("settings read from %s", found)
    if kind == "local":
        config = LLMConfig.local()
    else:
        try:
            config = LLMConfig.from_env()
        except LLMError as exc:
            where = found or "a .env file in " + ", ".join(str(c.parent) for c in envfile.default_candidates())
            sys.exit("error: %s; looked in the environment and %s. Use --env-file PATH for another file, "
                     "or --guide local" % (exc, where))
    where = "on this machine" if config.is_local else "ONLINE, requests go to %s" % config.base_url
    log.info("guide enabled: %s (%s)", config.model, where)
    return OpenAICompatClient(config), "%s · %s" % (config.model, "local" if config.is_local else "cloud")


def _knowledge(args):
    """The local knowledge base for the guide, or None with --no-rag."""
    if getattr(args, "no_rag", False):
        return None
    from .rag import KnowledgeBase
    from .rag.embed import OllamaEmbedder
    embedder = None if args.rag_mode == "bm25" else OllamaEmbedder()
    kb = KnowledgeBase.load(embedder, mode=args.rag_mode)
    d = kb.describe()
    log.info("knowledge base: %d documents (%d from the FreeCAD wiki), %s retrieval%s", d["documents"],
             d["wiki_documents"], d["mode"], (" (%s)" % d["vector_error"]) if d["vector_error"] and embedder else "")
    return kb


def _wait_for_signal() -> None:
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    stop.wait()


def brain_config(args):
    from .brain.policy import PolicyConfig
    from .brain.service import ServiceConfig
    return ServiceConfig(backend=args.backend, feedback_level=args.level,
                         policy=PolicyConfig(allow_inferred_warnings=not getattr(args, "no_inferred_warnings", False)))


def _transcriber(args):
    """Local Whisper for push-to-talk questions, or None without --voice."""
    if not args.voice:
        return None
    if not args.guide:
        sys.exit("error: --voice needs --guide (spoken questions go to the guide)")
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        sys.exit("error: --voice only listens on this machine; drop --host or use 127.0.0.1")
    from .guide import voice
    if not voice.available():
        sys.exit("error: voice needs faster-whisper: uv sync --extra voice")
    log.info("voice: push-to-talk, local Whisper (%s)", voice.WHISPER_MODEL)
    transcriber = voice.WhisperTranscriber()
    threading.Thread(target=transcriber.warm_up, name="apex-whisper-load", daemon=True).start()
    return transcriber


def _run(args) -> None:
    chat, backend, knowledge = None, "", None
    transcribe = _transcriber(args)
    if args.guide:
        chat, backend = _chat_client(args.guide, args.env_file)
        knowledge = _knowledge(args)
        if knowledge is not None:
            backend += " · RAG " + knowledge.describe()["mode"]
    app = ApexApp(
        host=args.host, port=args.port, qcad_in=args.qcad_in, qcad_out=args.qcad_out,
        chat=chat, demo=args.demo, knowledge=knowledge, guide_backend=backend, guide_level=args.guide_level,
        on_event=(lambda e: print(e.to_json(), flush=True)) if args.echo else None,
        brain=not args.no_brain, brain_config=brain_config(args), record=args.record,
        inferrer=None if args.no_brain else load_inferrer(args),
        dashboard_port=args.dashboard_port if args.dashboard else None, transcribe=transcribe)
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
        log.info("learned intent %s (%s); %s", inferrer.version, inferrer.variant,
                 "inferred warnings off (shown on request only)" if getattr(args, "no_inferred_warnings", False)
                 else "EXPERIMENTAL: confident inferred intent may raise warnings")
    return inferrer


PLUGIN_DIR = Path(__file__).resolve().parents[2] / "plugins" / "freecad" / "Cangi"


def _desktop(args) -> int:
    """The standalone desktop app. It shares widgets with the FreeCAD adapter (cangi_freecad), which a
    checkout keeps under plugins/; the packaged app bundles it."""
    import importlib.util
    if importlib.util.find_spec("PySide6") is None:
        sys.exit("error: the desktop app needs PySide6: uv sync --extra desktop")
    if importlib.util.find_spec("cangi_freecad") is None:
        if not PLUGIN_DIR.is_dir():
            sys.exit("error: cangi_freecad not found; run from a checkout or use the packaged app")
        sys.path.insert(0, str(PLUGIN_DIR))
    from .desktop import main as desktop_main
    argv = (["--port", str(args.port)] if args.port is not None else []) + (["--smoke-test"] if args.smoke_test else [])
    return desktop_main(argv)


def _replay(args) -> int:
    from .brain.replay import read, replay
    result = replay(read(args.recording))
    if result.get("warning"):
        print("warning: " + result["warning"])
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


def _rag(args) -> int:
    from pathlib import Path
    from .rag import KnowledgeBase
    from .rag.corpus import CURATED
    from .rag.embed import OllamaEmbedder
    if args.rag_cmd == "import-wiki":
        from .rag.wiki import PAGES, import_pages
        result = import_pages(args.pages or PAGES)
        print("%d pages imported into %s, %d failed" % (len(result["imported"]), result["folder"][0],
                                                       len(result["failed"])))
        print("Run `apex rag build` to embed them.")
        return 1 if not result["imported"] else 0
    folders = [CURATED] if getattr(args, "curated_only", False) else None
    if args.rag_cmd == "eval-tools":
        from .guide import tooleval
        kb = KnowledgeBase.load(None, folders=folders, mode="bm25")
        result = tooleval.evaluate(tooleval.load_queries(), kb=kb)
        text = tooleval.report(result)
        print(text)
        if args.report:
            Path(args.report).parent.mkdir(parents=True, exist_ok=True)
            Path(args.report).write_text(text + "\n")
        return 1 if args.check and tooleval.best(result)["retrieval_hit"] < result["target"] else 0
    embedder = None if args.mode == "bm25" else OllamaEmbedder()
    kb = KnowledgeBase.load(embedder, folders=folders, mode=args.mode)
    d = kb.describe()
    if args.rag_cmd == "build":
        print("%d documents (%d from the FreeCAD wiki), %d passages; retrieval %s%s"
              % (d["documents"], d["wiki_documents"], d["passages"], d["mode"],
                 (" (vector search off: %s)" % d["vector_error"]) if d["vector_error"] and embedder else ""))
        return 0
    if args.rag_cmd == "search":
        for i, p in enumerate(kb.search(args.query, "freecad", args.k), 1):
            print("[%d] %.4f  %s  (%s)\n    %s" % (i, p.score, p.title, p.source, p.citation()["snippet"]))
        return 0
    from .rag.evaluate import evaluate, load_queries, report
    modes = ("bm25",) if args.mode == "bm25" else ("bm25", "vector", "hybrid")
    result = evaluate(kb, load_queries(), modes)
    text = report(result)
    print(text)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(text + "\n")
    if args.check and result["modes"]["bm25"]["mrr"] < result["target_mrr"]:
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="apex", description="APEX GUI: on-device CAD tutor")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run the tutor: telemetry hub, brain and optional features")
    r.add_argument("--host", default="127.0.0.1")
    r.add_argument("--port", type=int, default=8765)
    r.add_argument("--qcad-in", help="JSONL file written by the QCAD plugin")
    r.add_argument("--qcad-out", help="frame file read by the QCAD plugin")
    r.add_argument("--guide", nargs="?", const="cloud", choices=["cloud", "local"],
                   help="enable the LLM guide: cloud (default; online, needs CANGI_LLM_API_KEY, see "
                        "--env-file) or local (Ollama, model APEX_LOCAL_LLM_MODEL, default qwen3.5:4b)")
    r.add_argument("--env-file", metavar="PATH",
                   help="read the guide's settings (CANGI_LLM_API_KEY, CANGI_LLM_BASE_URL, CANGI_LLM_MODEL) from "
                        "this file; default: .env in the current folder, else in the project folder. "
                        "Variables already set in the shell take priority")
    r.add_argument("--guide-level", choices=["basic", "intermediate", "advanced"], default="basic",
                   help="how much the guide spells out: basic (default; every click, including switching "
                        "workbench), intermediate or advanced. Can be changed in the FreeCAD dock and dashboard")
    r.add_argument("--voice", action="store_true",
                   help="ask the guide by voice: hold Alt+Space in FreeCAD. Transcribed on this machine with "
                        "Whisper (needs uv sync --extra voice; Linux, parec); only the text reaches the guide")
    r.add_argument("--no-rag", action="store_true", help="guide without the local knowledge base")
    r.add_argument("--rag-mode", choices=["hybrid", "bm25", "vector"], default="bm25",
                   help="retrieval: BM25 (default; best on the retrieval eval, no model needed), "
                        "BM25 + Ollama embeddings, or embeddings only")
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
    r.add_argument("--no-inferred-warnings", action="store_true",
                   help="show inferred intent on request only (by default a confident inference may warn; "
                        "experimental, the model is trained on synthetic data)")
    add_log_options(r)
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

    g = sub.add_parser("rag", help="local knowledge base for the guide: build, search, evaluate, import")
    gs = g.add_subparsers(dest="rag_cmd", required=True)
    gb = gs.add_parser("build", help="embed the corpus now (otherwise done on first use)")
    gq = gs.add_parser("search", help="show what the guide would retrieve for a question")
    gq.add_argument("query")
    gq.add_argument("-k", type=int, default=4)
    ge = gs.add_parser("eval", help="MRR@3 and recall@3 for BM25, vector and hybrid retrieval")
    ge.add_argument("--report", help="also write the text report here")
    ge.add_argument("--curated-only", action="store_true", help="leave out imported wiki pages")
    ge.add_argument("--check", action="store_true", help="exit 1 when BM25 (the default) is below the MRR target")
    gb.add_argument("--mode", choices=["hybrid", "bm25", "vector"], default="hybrid")
    gq.add_argument("--mode", choices=["hybrid", "bm25", "vector"], default="bm25")
    ge.add_argument("--mode", choices=["hybrid", "bm25", "vector"], default="hybrid",
                    help="bm25: BM25 only; otherwise compare all three")
    gt = gs.add_parser("eval-tools", help="which tools reach the guide prompt: hit rate on team-written questions")
    gt.add_argument("--report", help="also write the text report here")
    gt.add_argument("--curated-only", action="store_true", help="leave out imported wiki pages")
    gt.add_argument("--check", action="store_true", help="exit 1 when the hit rate is below the target")
    gw = gs.add_parser("import-wiki", help="fetch selected FreeCAD wiki pages once (online), for offline use")
    gw.add_argument("pages", nargs="*", help="page names (default: the built-in list)")
    g.set_defaults(func=_rag)

    rp = sub.add_parser("replay", help="replay a recording and check its decisions reproduce")
    rp.add_argument("recording")
    rp.set_defaults(func=_replay)

    d = sub.add_parser("desktop", help="open the standalone desktop app (needs uv sync --extra desktop)")
    d.add_argument("--port", type=int, help="local CAD connection port (default: the one in Settings)")
    d.add_argument("--smoke-test", action="store_true", help="open, check the local CAD service, and exit")
    d.set_defaults(func=_desktop)
    return p


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    configure_logging(args, args.cmd == "run")
    code = args.func(args)
    if code:
        sys.exit(code)
