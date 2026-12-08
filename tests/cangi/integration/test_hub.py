import pytest

from cangi.bus import EventBus
from cangi.hub import Hub
from tests.helpers import wait_for

pytestmark = pytest.mark.integration


@pytest.fixture
def hub():
    bus = EventBus()
    got = []
    bus.subscribe(got.append)
    bus.start()
    h = Hub(bus, port=0)
    h.start()
    h.got = got
    yield h
    h.stop()
    bus.stop()


def test_event_reaches_bus(hub, connect, make_raw):
    c = connect(hub.address)
    c.send(dict(make_raw(ts=5), platform="freecad"))
    assert wait_for(lambda: len(hub.got) == 1)
    assert hub.got[0].platform == "freecad" and hub.got[0].timestamp_ns == 5


def test_bad_lines_do_not_break_connection(hub, connect, make_raw):
    c = connect(hub.address)
    c.sock.sendall(b"garbage\n[1,2]\n{\"no\":\"platform\"}\n")
    c.send(dict(make_raw(ts=7), platform="freecad"))
    assert wait_for(lambda: len(hub.got) == 1)


def test_broadcast_reaches_all_clients(hub, connect):
    a, b = connect(hub.address), connect(hub.address)
    assert wait_for(lambda: hub.client_count() == 2)
    hub.send({"op": "overlay", "seq": 1, "steps": []})
    assert a.recv()["seq"] == 1
    assert b.recv()["seq"] == 1


def test_late_client_gets_last_frame(hub, connect):
    hub.send({"op": "overlay", "seq": 4, "steps": []})
    c = connect(hub.address)
    assert c.recv()["seq"] == 4


def test_disconnected_client_is_removed(hub, connect):
    c = connect(hub.address)
    assert wait_for(lambda: hub.client_count() == 1)
    c.close()
    assert wait_for(lambda: hub.client_count() == 0)
    hub.send({"op": "overlay", "seq": 1, "steps": []})


def test_plugins_get_their_log_level_on_connect_and_can_send_logs(connect, tmp_path, caplog):
    import logging

    from cangi import logs
    from cangi.app import Pipeline
    logs._settings = logs.Settings(logging.INFO, {"freecad": logging.DEBUG}, None)
    p = Pipeline(port=0)
    p.start()
    try:
        c = connect(p.hub.address)
        hello = c.recv(greetings=True)
        assert hello == {"op": "log_config", "levels": {"freecad": "DEBUG", "autocad": "INFO", "qcad": "INFO"}}
        with caplog.at_level(logging.INFO, logger="plugin"):
            c.send({"platform": "autocad", "op": "log", "level": "WARN", "source": "autocad/link",
                    "message": "reconnecting"})
            from tests.helpers import wait_for
            wait_for(lambda: any(r.getMessage() == "reconnecting" for r in caplog.records))
        rec = next(r for r in caplog.records if r.getMessage() == "reconnecting")
        assert rec.levelno == logging.WARNING and rec.source == "autocad/link"
    finally:
        p.stop()
        logs._settings = None


def test_hub_knows_which_apps_are_connected_and_which_was_used_last(hub, connect, make_raw):
    freecad, qcad = connect(hub.address), connect(hub.address)
    freecad.send(dict(make_raw(ts=1), platform="freecad"))
    assert wait_for(lambda: "freecad" in hub.platforms())
    qcad.send({"op": "cad_state", "platform": "qcad", "state": {}})
    assert wait_for(lambda: "qcad" in hub.platforms())
    apps = hub.platforms()
    assert apps["qcad"] > apps["freecad"]
    logger = connect(hub.address)          # a client that has only logged is connected but not active
    logger.send({"op": "log", "platform": "autocad", "level": "INFO", "message": "hello"})
    assert wait_for(lambda: "autocad" in hub.platforms())
    assert hub.platforms()["autocad"] == 0.0
    qcad.close()
    assert wait_for(lambda: set(hub.platforms()) == {"freecad", "autocad"})
