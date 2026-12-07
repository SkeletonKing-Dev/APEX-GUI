"""FreeCAD plugin logging: same line format as the core, levels, Report view, forwarding to APEX."""
import io
import logging
import sys
from types import SimpleNamespace as NS

import pytest

from cangi import logs as core
from cangi_freecad import logs


@pytest.fixture
def plugin_log(tmp_path, monkeypatch):
    monkeypatch.delenv("APEX_LOG_LEVEL", raising=False)
    sent, printed = [], []
    console = NS(PrintError=lambda t: printed.append(("error", t)), PrintWarning=lambda t: printed.append(("warn", t)),
                 PrintMessage=lambda t: printed.append(("msg", t)), PrintLog=lambda t: printed.append(("log", t)))
    monkeypatch.setitem(sys.modules, "FreeCAD", NS(Console=console))
    path = logs.setup(send=sent.append, folder=tmp_path)
    yield NS(sent=sent, printed=printed, path=path)
    for h in list(logs.log.handlers):
        logs.log.removeHandler(h)
        h.close()


def test_plugin_and_core_write_identical_lines():
    r = logging.LogRecord("cangi.scene", logging.ERROR, __file__, 1, "scene overlay failed", None, None)
    assert logs.Formatter().format(r) == core.Formatter("freecad").format(r)
    assert logs.log_dir() == core.log_dir()


def test_level_spec_precedence(monkeypatch):
    assert logs.level_from("") is None
    assert logs.level_from("WARN") == logging.WARNING
    assert logs.level_from("INFO,plugins=DEBUG") == logging.DEBUG
    assert logs.level_from("DEBUG,freecad=ERROR,plugins=INFO") == logging.ERROR
    assert logs.level_from("guide=DEBUG") is None


def test_records_go_to_file_report_view_and_apex(plugin_log):
    log = logging.getLogger("cangi.scene")
    log.info("drawn")
    log.debug("hidden at INFO")
    try:
        raise RuntimeError("No SWIG wrapped library loaded")
    except RuntimeError:
        log.exception("scene overlay failed")
    text = plugin_log.path.read_text()
    assert plugin_log.path.name == "freecad-plugin.log"
    assert "| INFO  | freecad/scene    | drawn" in text and "hidden" not in text
    assert "    RuntimeError: No SWIG wrapped library loaded" in text
    assert [k for k, _ in plugin_log.printed] == ["msg", "error"]
    err = plugin_log.sent[-1]
    assert err["op"] == "log" and err["level"] == "ERROR" and err["source"] == "freecad/scene"
    assert err["message"].startswith("scene overlay failed\nTraceback")


def test_apex_sets_the_level_unless_the_environment_did(plugin_log, monkeypatch):
    logs.apply_config({"op": "log_config", "levels": {"freecad": "DEBUG"}})
    logging.getLogger("cangi.client").debug("now visible")
    assert any(m["message"] == "now visible" for m in plugin_log.sent)
    monkeypatch.setenv("APEX_LOG_LEVEL", "ERROR")
    logs.setup(send=plugin_log.sent.append, folder=plugin_log.path.parent)
    logs.apply_config({"op": "log_config", "levels": {"freecad": "DEBUG"}})
    assert logs.log.level == logging.ERROR


def test_forwarded_record_is_logged_by_the_core_under_its_source(plugin_log, tmp_path):
    logging.getLogger("cangi.cadstate").warning("could not read the CAD state")
    message = dict(plugin_log.sent[-1], platform="freecad")
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        core.setup("INFO", str(tmp_path / "core"), stream=io.StringIO())
        core.forward(message)
        assert "| WARN  | freecad/cadstate | could not read the CAD state" in (tmp_path / "core" / "apex.log").read_text()
    finally:
        for h in list(root.handlers):
            if getattr(h, "_apex", False):
                root.removeHandler(h)
                h.close()
        root.handlers[:] = before
        core._settings = None
