"""Logging for the FreeCAD plugin, in the same format as APEX (see cangi.logs in the core).

    2026-12-07 16:42:10.123 | ERROR | freecad/scene    | scene overlay failed

Records of the plugin's loggers (cangi.*) go to:
  - freecad-plugin.log in the APEX log folder (APEX_LOG_DIR, else the per-user log folder);
  - FreeCAD's Report view (and its terminal output): errors, warnings and messages, debug as log;
  - APEX, as {"op": "log"} messages, so `apex run` shows them with the core's own output.

The level comes from APEX_LOG_LEVEL ("DEBUG", or "INFO,freecad=DEBUG") when it is set, else from
the log_config message APEX sends on connect, else INFO. This file runs inside FreeCAD, without the
core package, so the format code is a copy of the core's; a test keeps the two identical.
"""
import logging
import logging.handlers
import os
import sys
import time
from pathlib import Path

COMPONENT = "freecad"
FILE_NAME = "freecad-plugin.log"
SOURCE_WIDTH = 16
LEVEL_NAMES = {logging.DEBUG: "DEBUG", logging.INFO: "INFO", logging.WARNING: "WARN",
               logging.ERROR: "ERROR", logging.CRITICAL: "ERROR"}
LEVELS = {"DEBUG": logging.DEBUG, "INFO": logging.INFO, "WARN": logging.WARNING, "WARNING": logging.WARNING,
          "ERROR": logging.ERROR, "CRITICAL": logging.CRITICAL}
ROOT = "cangi"

log = logging.getLogger(ROOT)


def log_dir():
    configured = os.environ.get("APEX_LOG_DIR")
    if configured:
        return Path(configured).expanduser()
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "APEX-GUI" / "Logs"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / "APEX-GUI"
    state = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(state) / "apex-gui" / "logs"


def source_of(record):
    explicit = getattr(record, "source", None)
    if explicit:
        return explicit
    name = record.name[len(ROOT) + 1:] if record.name.startswith(ROOT + ".") else "main"
    return "%s/%s" % (COMPONENT, name)


class Formatter(logging.Formatter):
    def __init__(self, with_date=True):
        super().__init__()
        self.with_date = with_date

    def format(self, record):
        t = self.formatTime(record, "%Y-%m-%d %H:%M:%S" if self.with_date else "%H:%M:%S")
        head = "%s.%03d | %-5s | %-*s | " % (t, record.msecs, LEVEL_NAMES.get(record.levelno, record.levelname),
                                             SOURCE_WIDTH, source_of(record))
        text = record.getMessage()
        if record.exc_info:
            text += "\n" + self.formatException(record.exc_info)
        lines = text.splitlines() or [""]
        return head + lines[0] + "".join("\n    " + line for line in lines[1:])


class ReportViewHandler(logging.Handler):
    """FreeCAD's Report view (Console)."""

    def emit(self, record):
        try:
            import FreeCAD
            text = self.format(record) + "\n"
            if record.levelno >= logging.ERROR:
                FreeCAD.Console.PrintError(text)
            elif record.levelno >= logging.WARNING:
                FreeCAD.Console.PrintWarning(text)
            elif record.levelno >= logging.INFO:
                FreeCAD.Console.PrintMessage(text)
            else:
                FreeCAD.Console.PrintLog(text)
        except Exception:
            pass


class ForwardHandler(logging.Handler):
    """Sends records to APEX through send(message); queued by the client while offline."""

    def __init__(self, send):
        super().__init__()
        self.send = send

    def emit(self, record):
        try:
            text = record.getMessage()
            if record.exc_info:
                text += "\n" + logging.Formatter().formatException(record.exc_info)
            self.send({"op": "log", "ts": time.time_ns(), "level": LEVEL_NAMES.get(record.levelno, "INFO"),
                       "source": source_of(record), "message": text})
        except Exception:
            pass


def level_from(spec, component=COMPONENT):
    """This plugin's level from a spec such as "INFO,freecad=DEBUG" (component entry, then
    "plugins", then the bare default); None when the spec gives none."""
    found = {}
    for part in (spec or "").split(","):
        name, sep, value = part.strip().partition("=")
        key, level = (name.strip(), value) if sep else ("", name)
        level = LEVELS.get(level.strip().upper())
        if level is not None:
            found[key] = level
    for key in (component, "plugins", ""):
        if key in found:
            return found[key]
    return None


_state = {"from_env": False, "forward": None}


def setup(send=None, folder=None, report_view=True):
    """Configure the plugin's loggers. Safe to call again (handlers are replaced)."""
    for h in list(log.handlers):
        log.removeHandler(h)
        h.close()
    log.propagate = False
    env_level = level_from(os.environ.get("APEX_LOG_LEVEL", ""))
    _state["from_env"] = env_level is not None
    log.setLevel(env_level if env_level is not None else logging.INFO)
    path = None
    try:
        folder = Path(folder) if folder else log_dir()
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / FILE_NAME
        handler = logging.handlers.RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        handler.setFormatter(Formatter())
        log.addHandler(handler)
    except OSError:
        path = None
    if report_view:
        rv = ReportViewHandler()
        rv.setFormatter(Formatter(with_date=False))
        log.addHandler(rv)
    if send is not None:
        fwd = ForwardHandler(send)
        log.addHandler(fwd)
        _state["forward"] = fwd
    return path


def apply_config(frame):
    """log_config from APEX: use its level for this plugin unless APEX_LOG_LEVEL set one."""
    if _state["from_env"]:
        return
    level = LEVELS.get(str((frame.get("levels") or {}).get(COMPONENT, "")).upper())
    if level is not None and level != log.level:
        log.setLevel(level)
        logging.getLogger("cangi.plugin").info("log level set by APEX: %s", LEVEL_NAMES[level])
