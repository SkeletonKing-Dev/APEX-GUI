import os
import sys

_here = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else None
if _here and _here not in sys.path:
    sys.path.append(_here)


def _autostart():
    try:
        import cangi_freecad
        cangi_freecad.start()
    except Exception:
        import traceback
        import FreeCAD
        FreeCAD.Console.PrintError("APEX plugin failed to start:\n%s" % traceback.format_exc())


if os.environ.get("CANGI_AUTOSTART", "1") != "0":
    from PySide import QtCore
    QtCore.QTimer.singleShot(0, _autostart)
