"""Which CAD application a question from the desktop app is about (no Qt, so it is tested in CI)."""
from typing import Dict, Optional

# CAD applications the desktop chat can ask about; "auto" picks the connected one used last.
GUIDE_APPS = (("freecad", "FreeCAD"), ("qcad", "QCAD"), ("autocad", "AutoCAD"))
GUIDE_APP_SETTING = "guide/app"


def guide_app(choice: str, connected: Dict[str, float]) -> Optional[str]:
    """The platform a desktop question is for: the chosen app, or with "auto" the connected app with the
    most recent activity ({platform: last activity}, see cangi.hub.Hub.platforms). None if there is none."""
    if choice in dict(GUIDE_APPS):
        return choice
    if connected:
        return max(connected, key=lambda platform: connected[platform])
    return None


def auto_label(connected: Dict[str, float]) -> str:
    """"Auto (QCAD)": the selector's first entry, naming the app Auto would use now."""
    detected = guide_app("auto", connected)
    return "Auto (%s)" % dict(GUIDE_APPS).get(detected, detected) if detected else "Auto (no CAD app)"
