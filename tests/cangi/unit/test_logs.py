import io
import logging

import pytest

from cangi import logs


@pytest.fixture
def restore_logging():
    root = logging.getLogger()
    before = (list(root.handlers), root.level)
    names = ["apex", "cangi", "plugin", "apex.guide", "cangi.guide", "plugin.freecad", "apex.hub", "cangi.hub"]
    levels = {n: logging.getLogger(n).level for n in names}
    yield
    for h in list(root.handlers):
        if getattr(h, "_apex", False):
            root.removeHandler(h)
            h.close()
    root.handlers[:] = before[0]
    root.setLevel(before[1])
    for n, level in levels.items():
        logging.getLogger(n).setLevel(level)
    logs._settings = None


def record(name="apex.guide", level=logging.INFO, msg="hello", **extra):
    r = logging.LogRecord(name, level, __file__, 1, msg, None, None)
    r.__dict__.update(extra)
    return r


def test_line_format_names_time_level_and_source():
    line = logs.Formatter("apex").format(record(level=logging.WARNING))
    date, rest = line.split(" ", 1)
    assert len(date) == 10 and rest[12:] == " | WARN  | apex/guide       | hello"


def test_core_names_plugin_sources_and_tracebacks():
    f = logs.Formatter("freecad", with_date=False)
    assert "| freecad/scene    |" in f.format(record("cangi.scene"))
    assert "| apex/main        |" in logs.Formatter("apex").format(record("apex"))
    assert "| qcad/socket      |" in f.format(record("plugin.qcad.socket", source="qcad/socket"))
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        import sys
        r = record("cangi.scene", logging.ERROR, "failed")
        r.exc_info = sys.exc_info()
    lines = f.format(r).splitlines()
    assert lines[0].endswith("| failed") and lines[1].startswith("    Traceback") and lines[-1] == "    RuntimeError: boom"


def test_level_specs():
    assert logs.parse_spec("") == (logging.INFO, {})
    assert logs.parse_spec("warn, guide=DEBUG ,freecad=error") == (
        logging.WARNING, {"guide": logging.DEBUG, "freecad": logging.ERROR})
    with pytest.raises(ValueError, match="LOUD"):
        logs.parse_spec("LOUD")
    assert logs.logger_names("guide") == ["apex.guide", "cangi.guide"]
    assert logs.logger_names("freecad") == ["plugin.freecad"]
    assert logs.plugin_level(logging.INFO, {"plugins": logging.DEBUG}, "qcad") == logging.DEBUG
    assert logs.plugin_level(logging.INFO, {"plugins": logging.DEBUG, "qcad": logging.ERROR}, "qcad") == logging.ERROR


def test_log_folder_survives_reboots_and_can_be_overridden(monkeypatch, tmp_path):
    monkeypatch.delenv("APEX_LOG_DIR", raising=False)
    monkeypatch.setattr(logs.sys, "platform", "linux")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    assert logs.log_dir() == tmp_path / "state" / "apex-gui" / "logs"
    monkeypatch.setattr(logs.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert logs.log_dir() == tmp_path / "local" / "APEX-GUI" / "Logs"
    monkeypatch.setenv("APEX_LOG_DIR", str(tmp_path / "mine"))
    assert logs.log_dir() == tmp_path / "mine"


def test_setup_writes_the_file_and_applies_per_source_levels(tmp_path, restore_logging):
    out = io.StringIO()
    settings = logs.setup("INFO,guide=DEBUG,hub=ERROR,freecad=DEBUG", str(tmp_path), stream=out)
    logging.getLogger("apex.guide").debug("guide detail")
    logging.getLogger("cangi.hub").warning("hub noise")
    logging.getLogger("apex.brain").info("brain info")
    text = (tmp_path / "apex.log").read_text()
    assert settings.file == tmp_path / "apex.log"
    assert "| DEBUG | apex/guide       | guide detail" in text and "brain info" in text and "hub noise" not in text
    assert "guide detail" in out.getvalue() and out.getvalue()[2] == ":"      # console: time only
    assert settings.plugin_level("freecad") == "DEBUG" and settings.plugin_level("qcad") == "INFO"


def test_plugin_records_are_logged_under_their_own_source(tmp_path, restore_logging):
    logs.setup("INFO", str(tmp_path), stream=io.StringIO())
    logs.forward({"op": "log", "platform": "freecad", "level": "ERROR", "source": "freecad/scene",
                  "message": "scene overlay failed\nTraceback ...\nRuntimeError: x"})
    logs.forward({"op": "log", "platform": "qcad", "level": "DEBUG", "source": "qcad/socket", "message": "hidden"})
    text = (tmp_path / "apex.log").read_text()
    assert "| ERROR | freecad/scene    | scene overlay failed\n    Traceback ...\n    RuntimeError: x" in text
    assert "hidden" not in text


def test_a_bad_level_is_a_clear_cli_error():
    from apex.cli import main
    with pytest.raises(SystemExit, match="unknown log level 'LOUD'"):
        main(["run", "--log-level", "LOUD", "--no-log-file"])
