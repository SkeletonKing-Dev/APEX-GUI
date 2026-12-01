import argparse
import logging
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


def _run(args) -> None:
    app = ApexApp(
        host=args.host, port=args.port, qcad_in=args.qcad_in, qcad_out=args.qcad_out,
        chat=_chat_client() if args.guide else None, demo=args.demo,
        on_event=(lambda e: print(e.to_json(), flush=True)) if args.echo else None)
    app.start()
    host, port = app.hub_address
    log.info("plugins connect to %s:%d", host, port)
    _wait_for_signal()
    app.stop()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="apex", description="APEX GUI: on-device CAD tutor")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run the tutor: telemetry hub, brain and optional features")
    r.add_argument("--host", default="127.0.0.1")
    r.add_argument("--port", type=int, default=8765)
    r.add_argument("--qcad-in", help="JSONL file written by the QCAD plugin")
    r.add_argument("--qcad-out", help="frame file read by the QCAD plugin")
    r.add_argument("--guide", action="store_true",
                   help="enable the temporary LLM guide (online; needs CANGI_LLM_API_KEY)")
    r.add_argument("--demo", action="store_true", help="cangi's fixed demo overlay on every change")
    r.add_argument("--echo", action="store_true", help="print normalized events")
    r.add_argument("--log-level", default="INFO")
    r.set_defaults(func=_run)
    return p


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=getattr(args, "log_level", "INFO"),
                        format="%(levelname)s %(name)s: %(message)s")
    args.func(args)
