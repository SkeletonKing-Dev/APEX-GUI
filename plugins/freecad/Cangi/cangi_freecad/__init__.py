import logging
import os
import time

_running = {}
log = logging.getLogger("cangi.plugin")


def start(host=None, port=None):
    if _running:
        return
    import FreeCAD
    import FreeCADGui as Gui
    from .cadstate import StatePublisher
    from .commands import CommandPublisher
    from .client import Client
    from .hud import Hud
    from .observers import DocObserver, GuiDocObserver, SelObserver, context
    from .qt import QtCore
    from .snapshot import SnapshotTracker
    from .watcher import SketchWatcher

    class Bridge(QtCore.QObject):
        frame = QtCore.Signal(object)
        connected = QtCore.Signal()
        disconnected = QtCore.Signal()

    host = host or os.environ.get("CANGI_HOST", "127.0.0.1")
    port = int(port or os.environ.get("CANGI_PORT", "8765"))

    from . import logs
    bridge = Bridge()
    client = Client("freecad", host, port, on_frame=bridge.frame.emit, on_connect=bridge.connected.emit,
                    on_disconnect=bridge.disconnected.emit)
    log_file = logs.setup(send=client.send)
    log.info("APEX plugin starting (FreeCAD %s), APEX at %s:%d; log file %s",
             ".".join(FreeCAD.Version()[:3]), host, port, log_file or "not writable")
    tracker = SnapshotTracker(client.send, ".".join(FreeCAD.Version()[:3]))
    watcher = SketchWatcher(
        tracker,
        schedule=lambda ms, fn: QtCore.QTimer.singleShot(ms, fn),
        resolve=_resolve, pending_transaction=_pending_transaction,
        sketches_of=_sketches_of, in_edit=_in_edit)
    def send_voice(audio):
        # transient: a recording is never queued for later or replayed after a reconnect
        return client.send({"op": "guide", "action": "ask_audio", "audio": audio}, transient=True)

    hud = Hud(Gui.getMainWindow(),
              on_guide=lambda message: client.send(dict(message, op="guide")),
              on_diagnostic=lambda message: _diagnostic(client, watcher, message),
              scope=lambda: _active_scope(tracker),
              on_rendered=lambda finding_id: client.send(
                  {"op": "rendered", "finding_id": finding_id, "t_ns": time.monotonic_ns()}),
              # voice only to a core on this machine: the recording must not cross the network
              on_voice=send_voice if host in ("127.0.0.1", "localhost", "::1") else None)
    publisher = StatePublisher(client.send, schedule=lambda ms, fn: QtCore.QTimer.singleShot(ms, fn))
    bridge.frame.connect(hud.apply)
    bridge.connected.connect(watcher.reconnected)
    bridge.connected.connect(publisher.reconnected)
    commands = CommandPublisher(client.send, Gui.getMainWindow())
    bridge.connected.connect(lambda: QtCore.QTimer.singleShot(0, lambda: commands.publish(force=True)))
    bridge.connected.connect(lambda: hud.set_connected(True))
    bridge.disconnected.connect(lambda: hud.set_connected(False))
    watcher.on_focus = hud.rerender

    def emit(kind, entity_id, entity_type, props=None):
        client.send({"ts": time.time_ns(), "kind": kind, "id": entity_id,
                     "type": entity_type, "props": props or {}, "cmd": context()})
        publisher.changed()
        if kind == "slotInEdit":
            # Opening a sketch creates the Sketcher toolbars: resend the command list if it grew.
            QtCore.QTimer.singleShot(500, commands.publish)

    doc_obs = DocObserver(emit, on_activate=hud.rerender, watcher=watcher)
    sel_obs = SelObserver(emit)
    gui_obs = GuiDocObserver(watcher, on_change=publisher.changed, emit=emit)
    FreeCAD.addDocumentObserver(doc_obs)
    Gui.Selection.addObserver(sel_obs)
    try:
        Gui.addDocumentObserver(gui_obs)
    except Exception:
        gui_obs = None
    workbench_signal = getattr(Gui.getMainWindow(), "workbenchActivated", None)
    if workbench_signal is not None:
        workbench_signal.connect(lambda *_: publisher.changed())
        # Reported as an event, so a guide step "switch to Part Design" completes when it happens.
        workbench_signal.connect(lambda name, *_: emit("workbenchActivated", str(name), "workbench"))
        # A workbench loaded for the first time adds toolbars: resend the command list if it grew.
        workbench_signal.connect(lambda *_: QtCore.QTimer.singleShot(500, commands.publish))
    client.start()
    _running.update(client=client, hud=hud, bridge=bridge, doc_obs=doc_obs, sel_obs=sel_obs,
                    gui_obs=gui_obs, watcher=watcher, publisher=publisher)


def stop():
    if not _running:
        return
    log.info("APEX plugin stopping")
    import FreeCAD
    import FreeCADGui as Gui

    FreeCAD.removeDocumentObserver(_running["doc_obs"])
    Gui.Selection.removeObserver(_running["sel_obs"])
    if _running.get("gui_obs") is not None:
        try:
            Gui.removeDocumentObserver(_running["gui_obs"])
        except Exception:
            pass
    _running["client"].stop()
    _running["hud"].close()
    _running.clear()


# ----- FreeCAD lookups used by the sketch watcher (GUI thread) -------------------------------

def _resolve(document, name):
    import FreeCAD
    try:
        doc = FreeCAD.getDocument(document)
    except Exception:
        return None
    return doc.getObject(name) if doc else None


def _pending_transaction(document):
    import FreeCAD
    try:
        return bool(getattr(FreeCAD.getDocument(document), "HasPendingTransaction", False))
    except Exception:
        return False


def _sketches_of(document):
    import FreeCAD
    from .observers import SKETCH
    try:
        return [o for o in FreeCAD.getDocument(document).Objects if o.TypeId == SKETCH]
    except Exception:
        return []


def _in_edit():
    import FreeCADGui as Gui
    from .observers import SKETCH
    gdoc = Gui.ActiveDocument
    vp = gdoc.getInEdit() if gdoc else None
    if vp is not None and vp.Object.TypeId == SKETCH:
        return vp.Object.Document.Name, vp.Object.Name
    return None


def _active_scope(tracker):
    target = _in_edit()
    if not target:
        return None
    return {"epoch": tracker.epoch, "document": target[0], "sketch": target[1],
            "revision": tracker.revision_of(*target)}


def _diagnostic(client, watcher, message):
    """Dock actions for the brain: intent, check, dismiss, feedback level."""
    message = dict(message)
    if message.get("action") == "check":
        watcher.request_check()
    scope = _active_scope(watcher.tracker)
    if scope:
        scope.pop("revision", None)
        message.setdefault("scope", scope)
    client.send(dict(message, op="diagnostic"))
