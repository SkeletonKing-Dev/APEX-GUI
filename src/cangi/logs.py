"""Logging for APEX and its plugins: one line format, per-source levels, a log file per component.

Every line names its time, level and source:

    2026-12-07 16:42:10.123 | ERROR | freecad/scene    | scene overlay failed
    2026-12-07 16:42:10.140 | INFO  | apex/guide       | guide enabled: qwen3.5:4b (local)

The source is "<component>/<module>": the component is apex (the core), freecad, autocad or qcad. Plugins
write the same format to their own file and console, and send their records to APEX as
{"op": "log", ...}; APEX logs them under their original source (see forward()). APEX tells each
plugin its level when it connects ({"op": "log_config", "level": ...}).

Files go to a per-user log folder that survives reboots (not /tmp):
  Linux   $XDG_STATE_HOME/apex-gui/logs, default ~/.local/state/apex-gui/logs
  macOS   ~/Library/Logs/APEX-GUI
  Windows %LOCALAPPDATA%\\APEX-GUI\\Logs
APEX_LOG_DIR overrides it. Files rotate at 1 MB, keeping 3 old copies.

Level specs: "INFO", or a default plus per-source levels: "INFO,guide=DEBUG,freecad=DEBUG".
A source name is a module (guide, hub, brain.intent), a component (apex, freecad, autocad, qcad,
plugins for all three) or a full logger name.
"""
import logging
import logging.handlers
import os
import sys
from pathlib import Path
from typing import Dict, Optional, Tuple

FILE_BYTES = 1_000_000
FILE_COPIES = 3
SOURCE_WIDTH = 16
CORE = "apex"
LEVEL_NAMES = {logging.DEBUG: "DEBUG", logging.INFO: "INFO", logging.WARNING: "WARN",
               logging.ERROR: "ERROR", logging.CRITICAL: "ERROR"}
LEVELS = {"DEBUG": logging.DEBUG, "INFO": logging.INFO, "WARN": logging.WARNING, "WARNING": logging.WARNING,
          "ERROR": logging.ERROR, "CRITICAL": logging.CRITICAL}
COLORS = {"DEBUG": "\033[2m", "WARN": "\033[33m", "ERROR": "\033[31m"}
PLUGINS = ("freecad", "autocad", "qcad")
# Logger names of this process that belong to the APEX core (both packages run in it).
CORE_PREFIXES = ("apex.", "cangi.")


def log_dir() -> Path:
    configured = os.environ.get("APEX_LOG_DIR")
    if configured:
        return Path(configured).expanduser()
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "APEX-GUI" / "Logs"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / "APEX-GUI"
    state = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(state) / "apex-gui" / "logs"


def level_of(name: str) -> int:
    try:
        return LEVELS[name.strip().upper()]
    except KeyError:
        raise ValueError("unknown log level %r (use DEBUG, INFO, WARN or ERROR)" % name) from None


def parse_spec(spec: str) -> Tuple[int, Dict[str, int]]:
    """'INFO,guide=DEBUG' -> (INFO, {'guide': DEBUG})."""
    default, per_source = logging.INFO, {}
    for part in (spec or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "=" in part:
            name, level = part.split("=", 1)
            per_source[name.strip()] = level_of(level)
        else:
            default = level_of(part)
    return default, per_source


def logger_names(source: str):
    """Logger names a source in a level spec refers to."""
    if source in (CORE, "apex"):
        return ["apex", "cangi"]
    if source == "plugins":
        return ["plugin"]
    if source in PLUGINS:
        return ["plugin." + source]
    if source.startswith(("apex", "cangi", "plugin")):
        return [source]
    return ["apex." + source, "cangi." + source]


def plugin_level(default: int, per_source: Dict[str, int], platform: str) -> int:
    """The level to tell a plugin: its own entry, else "plugins", else the default."""
    return per_source.get(platform, per_source.get("plugins", default))


def source_of(record: logging.LogRecord, component: str) -> str:
    explicit = getattr(record, "source", None)
    if explicit:
        return explicit
    name = record.name
    for prefix in CORE_PREFIXES:
        if name.startswith(prefix):
            name = name[len(prefix):]
            break
    else:
        if name in ("apex", "cangi", "root"):
            name = "main"
    return "%s/%s" % (component, name)


class Formatter(logging.Formatter):
    """'<time> | LEVEL | source | message'; tracebacks follow on indented lines."""

    def __init__(self, component: str = CORE, with_date: bool = True, color: bool = False):
        super().__init__()
        self.component, self.with_date, self.color = component, with_date, color

    def format(self, record: logging.LogRecord) -> str:
        t = self.formatTime(record, "%Y-%m-%d %H:%M:%S" if self.with_date else "%H:%M:%S")
        level = LEVEL_NAMES.get(record.levelno, record.levelname)
        shown = "%-5s" % level
        if self.color and level in COLORS:
            shown = COLORS[level] + shown + "\033[0m"
        head = "%s.%03d | %s | %-*s | " % (t, record.msecs, shown, SOURCE_WIDTH, source_of(record, self.component))
        text = record.getMessage()
        if record.exc_info:
            text += "\n" + self.formatException(record.exc_info)
        if record.stack_info:
            text += "\n" + self.formatStack(record.stack_info)
        lines = text.splitlines() or [""]
        return head + lines[0] + "".join("\n    " + line for line in lines[1:])


def file_handler(name: str, folder: Optional[Path] = None, component: str = CORE) -> logging.Handler:
    folder = Path(folder) if folder else log_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(folder / name, maxBytes=FILE_BYTES, backupCount=FILE_COPIES,
                                                   encoding="utf-8")
    handler.setFormatter(Formatter(component, with_date=True))
    return handler


def console_handler(component: str = CORE, stream=None) -> logging.Handler:
    stream = stream or sys.stderr
    handler = logging.StreamHandler(stream)
    tty = getattr(stream, "isatty", lambda: False)() and not os.environ.get("NO_COLOR")
    handler.setFormatter(Formatter(component, with_date=False, color=tty))
    return handler


class Settings:
    """What setup() configured; the hub tells plugins their level from it."""

    def __init__(self, default: int, per_source: Dict[str, int], file: Optional[Path]):
        self.default, self.per_source, self.file = default, per_source, file

    def plugin_level(self, platform: str) -> str:
        return LEVEL_NAMES[plugin_level(self.default, self.per_source, platform)]


_settings: Optional[Settings] = None


def setup(spec: str = "", folder: Optional[str] = None, file_name: str = "apex.log", to_file: bool = True,
          stream=None) -> Settings:
    """Configure logging for the APEX process: console plus (by default) a rotating file.

    spec defaults to APEX_LOG_LEVEL, then INFO. Raises ValueError for a bad spec."""
    global _settings
    default, per_source = parse_spec(spec or os.environ.get("APEX_LOG_LEVEL", "") or "INFO")
    root = logging.getLogger()
    for h in list(root.handlers):
        if getattr(h, "_apex", False):
            root.removeHandler(h)
            h.close()
    handlers = [console_handler(CORE, stream)]
    path = None
    if to_file:
        try:
            handler = file_handler(file_name, Path(folder).expanduser() if folder else None)
            handlers.append(handler)
            path = Path(handler.baseFilename)
        except OSError as exc:
            print("warning: cannot write the log file (%s); logging to the terminal only" % exc, file=sys.stderr)
    for h in handlers:
        h._apex = True
        root.addHandler(h)
    root.setLevel(min([default] + list(per_source.values())))
    for h in handlers:
        h.setLevel(logging.NOTSET)
    logging.getLogger("apex").setLevel(default)
    logging.getLogger("cangi").setLevel(default)
    logging.getLogger("plugin").setLevel(default)
    for source, level in per_source.items():
        for name in logger_names(source):
            logging.getLogger(name).setLevel(level)
    _settings = Settings(default, per_source, path)
    return _settings


def settings() -> Settings:
    return _settings or Settings(logging.INFO, {}, None)


def forward(message: dict) -> None:
    """Log a record a plugin sent ({"op": "log", "level", "source", "message", "platform"})."""
    platform = str(message.get("platform") or "plugin")
    source = str(message.get("source") or platform)
    module = source.split("/", 1)[1] if "/" in source else "main"
    try:
        level = level_of(str(message.get("level") or "INFO"))
    except ValueError:
        level = logging.INFO
    logger = logging.getLogger("plugin.%s.%s" % (platform, module))
    logger.log(level, "%s", str(message.get("message", "")), extra={"source": source})


def add_log_options(parser) -> None:
    parser.add_argument("--log-level", metavar="SPEC",
                        help="DEBUG, INFO (default), WARN or ERROR, optionally per source: "
                             "'INFO,guide=DEBUG,freecad=DEBUG' (sources: modules such as guide, hub, brain; "
                             "apex; freecad, autocad, qcad or plugins). Plugins get their level from this "
                             "when they connect. Default: APEX_LOG_LEVEL, else INFO")
    parser.add_argument("--log-dir", metavar="PATH",
                        help="folder for the log files (default: APEX_LOG_DIR, else %s)" % log_dir())
    parser.add_argument("--no-log-file", action="store_true", help="log to the terminal only")


def configure_logging(args, long_running: bool) -> Optional[Settings]:
    """Logging for a CLI command. Long-running commands (run) also write a log file."""
    try:
        result = setup(getattr(args, "log_level", None) or "", getattr(args, "log_dir", None),
                       to_file=long_running and not getattr(args, "no_log_file", False))
    except ValueError as exc:
        sys.exit("error: --log-level: %s" % exc)
    if result.file is not None:
        logging.getLogger("apex").info("log file: %s", result.file)
    return result
