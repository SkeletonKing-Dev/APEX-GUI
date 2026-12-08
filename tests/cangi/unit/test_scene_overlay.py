"""The scene overlay must not fail when FreeCAD has no 3D view (Start page, no document)."""
import logging
import sys
from types import SimpleNamespace as NS

from cangi_freecad.scene import SceneOverlay, scene_graph

REGION = {"space": "world", "center": [0, 0, 0], "radius": 5, "text": "here"}


def with_gui(monkeypatch, gui):
    monkeypatch.setitem(sys.modules, "FreeCADGui", gui)
    coin = NS()
    monkeypatch.setitem(sys.modules, "pivy", NS(coin=coin))
    monkeypatch.setitem(sys.modules, "pivy.coin", coin)


def test_no_document_defers_quietly(monkeypatch, caplog):
    with_gui(monkeypatch, NS(ActiveDocument=None))
    caplog.set_level(logging.DEBUG, logger="cangi.scene")
    overlay = SceneOverlay(schedule=lambda ms, fn: None)
    overlay.show([], [REGION])
    assert overlay._root is None
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_view_without_a_scene_graph_is_not_an_error(monkeypatch):
    with_gui(monkeypatch, NS(ActiveDocument=NS(ActiveView=NS())))   # e.g. a spreadsheet or start page tab
    assert scene_graph() is None


def test_3d_view_scene_graph_is_found(monkeypatch):
    graph = object()
    with_gui(monkeypatch, NS(ActiveDocument=NS(ActiveView=NS(getSceneGraph=lambda: graph))))
    assert scene_graph() is graph


def test_deferred_overlay_is_drawn_once_a_3d_view_exists(monkeypatch):
    import cangi_freecad.scene as scene
    later, graph = [], NS(children=[])
    graph.addChild = graph.children.append
    view = {"graph": None}
    monkeypatch.setattr(scene, "build", lambda markers, rings, color: "root")
    monkeypatch.setattr(scene, "resolve_regions", lambda regions: regions)
    overlay = SceneOverlay(schedule=lambda ms, fn: later.append(fn), graph=lambda: view["graph"])
    overlay.show([], [REGION])
    overlay.show([], [REGION])
    assert len(later) == 1 and overlay._root is None           # one retry pending, nothing drawn
    later.pop()()
    assert len(later) == 1                                     # still no view: try again later
    view["graph"] = graph
    later.pop()()
    assert graph.children == ["root"] and later == []


def test_clear_cancels_a_deferred_overlay():
    later = []
    overlay = SceneOverlay(schedule=lambda ms, fn: later.append(fn), graph=lambda: None)
    overlay.show([], [REGION])
    overlay.clear()
    later.pop()()
    assert later == [] and overlay._root is None
