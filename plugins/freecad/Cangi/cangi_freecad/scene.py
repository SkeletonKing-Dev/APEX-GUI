"""Coin3D overlay drawn inside the active 3D view."""
import logging

from .hud_colors import DEFAULT_GEOMETRY, rgb
from .observers import SKETCH
from .plan import circle_points

log = logging.getLogger("cangi.scene")

# Same blue as the dock accent (style.ACCENT, #2f7fe0), so the HUD reads as APEX, not as an error.
COLOR = tuple(channel / 255 for channel in rgb(DEFAULT_GEOMETRY))
ROOT_NAME = "CangiHud"


def active_sketch():
    """The sketch being edited, else the most recent sketch in the active document."""
    import FreeCAD
    import FreeCADGui as Gui
    if Gui.ActiveDocument:
        vp = Gui.ActiveDocument.getInEdit()
        if vp is not None and vp.Object.TypeId == SKETCH:
            return vp.Object
    doc = FreeCAD.ActiveDocument
    sketches = [o for o in doc.Objects if o.TypeId == SKETCH] if doc else []
    return sketches[-1] if sketches else None


def resolve_regions(regions):
    """Regions to (world polyline, label position, text). Sketch coordinates go through the sketch placement."""
    import FreeCAD
    sketch = active_sketch() if any(r["space"] == "sketch" for r in regions) else None
    out = []
    for r in regions:
        pts = circle_points(r["center"], r["radius"])
        if r["space"] == "sketch" and sketch is not None:
            placement = getattr(sketch, "getGlobalPlacement", lambda: sketch.Placement)()
            vecs = [placement.multVec(FreeCAD.Vector(*p)) for p in pts]
            pts = [(v.x, v.y, v.z) for v in vecs]
        out.append((pts, pts[len(pts) // 4], r["text"]))
    return out


def build(markers, rings, color=COLOR):
    from pivy import coin
    root = coin.SoSeparator()
    root.setName(ROOT_NAME)
    depth = coin.SoDepthBuffer()
    depth.test.setValue(False)
    root.addChild(depth)
    light = coin.SoLightModel()
    light.model.setValue(coin.SoLightModel.BASE_COLOR)
    root.addChild(light)
    mat = coin.SoMaterial()
    mat.diffuseColor.setValue(*color)
    root.addChild(mat)
    style = coin.SoDrawStyle()
    style.lineWidth.setValue(3)
    root.addChild(style)
    font = coin.SoFont()
    font.size.setValue(14)
    root.addChild(font)
    for pts, label_at, text in rings:
        sep = coin.SoSeparator()
        coords = coin.SoCoordinate3()
        coords.point.setValues(0, len(pts), pts)
        line = coin.SoLineSet()
        line.numVertices.setValue(len(pts))
        sep.addChild(coords)
        sep.addChild(line)
        if text:
            sep.addChild(_label(coin, label_at, text))
        root.addChild(sep)
    for (x, y, z), text in markers:
        sep = coin.SoSeparator()
        pt = coin.SoCoordinate3()
        pt.point.setValue(x, y, z)
        ring = coin.SoMarkerSet()
        ring.markerIndex.setValue(coin.SoMarkerSet.CIRCLE_LINE_9_9)
        ring.numPoints.setValue(1)
        sep.addChild(pt)
        sep.addChild(ring)
        sep.addChild(_label(coin, (x, y, z), text))
        root.addChild(sep)
    return root


def _label(coin, at, text):
    sep = coin.SoSeparator()
    move = coin.SoTranslation()
    move.translation.setValue(*at)
    label = coin.SoText2()
    label.string.setValue("    " + text)
    sep.addChild(move)
    sep.addChild(label)
    return sep


def scene_graph():
    """The scene graph of the active 3D view, or None when there is no 3D view."""
    try:
        # getSceneGraph() returns a pivy object; without pivy.coin imported first it raises
        # "No SWIG wrapped library loaded".
        from pivy import coin  # noqa: F401
        import FreeCADGui as Gui
        doc = Gui.ActiveDocument
        view = doc.ActiveView if doc is not None else None
        return view.getSceneGraph() if view is not None and hasattr(view, "getSceneGraph") else None
    except Exception:
        log.warning("cannot get the 3D view's scene graph", exc_info=True)
        return None


RETRY_MS = 500


def _qt_schedule(ms, fn):
    from .qt import QtCore
    QtCore.QTimer.singleShot(ms, fn)


class SceneOverlay:
    def __init__(self, schedule=_qt_schedule, graph=None):
        """schedule(ms, fn) runs fn later on the GUI thread; graph() finds the 3D view's scene graph."""
        self._root = None
        self.color = COLOR
        self._graph = None
        self._schedule = schedule
        self._find_graph = graph or scene_graph
        self._pending = None
        self._retrying = False
        self._waiting = False   # logged "no 3D view" for the pending graphics

    def show(self, markers, regions):
        self.clear()
        if not markers and not regions:
            return
        graph = self._find_graph()
        if graph is None:
            # No 3D view yet (Start page, no document, or a non-3D tab). Keep the graphics and try
            # again shortly, so they appear once a 3D view exists.
            if not self._waiting:
                self._waiting = True
                log.info("no 3D view to draw in yet (start page or no document); the overlay will appear "
                         "when one opens")
            self._pending = (markers, regions)
            if not self._retrying:
                self._retrying = True
                self._schedule(RETRY_MS, self._retry)
            return
        self._waiting = False
        try:
            root = build(markers, resolve_regions(regions), self.color)
            graph.addChild(root)
        except Exception:
            log.exception("scene overlay failed (%d markers, %d regions)", len(markers), len(regions))
            return
        self._root, self._graph = root, graph
        log.debug("overlay drawn: %d markers, %d regions", len(markers), len(regions))

    def _retry(self):
        self._retrying = False
        if self._pending is not None:
            self.show(*self._pending)

    def clear(self):
        self._pending = None
        if self._root is not None:
            try:
                self._graph.removeChild(self._root)
            except Exception:
                pass
        self._root = self._graph = None
