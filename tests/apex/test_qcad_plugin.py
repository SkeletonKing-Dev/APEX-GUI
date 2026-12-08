import shutil
import sys
from pathlib import Path

import pytest

from apex.guide import catalog
from cangi.normalize import normalize

TOOLS = Path(__file__).resolve().parents[2] / "tools"


@pytest.mark.parametrize("kind, event_type", [("entityCreated", "object_created"),
                                              ("transactionUpdated", "object_modified"),
                                              ("entityDeleted", "object_deleted")])
def test_qcad_event_kinds(kind, event_type):
    event = normalize("qcad", {"ts": 1, "kind": kind, "id": "48", "type": "line"})
    assert (event.event_type, event.entity_type, event.entity_id) == (event_type, "line", "48")


def test_live_qcad_labels_keep_their_panel():
    live = {"labels": {"CircleCR": "Center, Radius", "Line2P": "Line from 2 Points", "Custom": "Mine"}}
    labels = catalog.qualify_live("qcad", live)["labels"]
    assert labels == {"CircleCR": "Circle: Center, Radius", "Line2P": "Line from 2 Points", "Custom": "Mine"}
    assert catalog.qualify_live("freecad", live) is live


def test_service_keeps_qualified_labels_from_the_plugin():
    from apex.guide.service import GuideService
    from cangi.presenter import OverlayPresenter
    from cangi.walkthrough import WalkthroughController
    controller = WalkthroughController()
    service = GuideService(None, controller, OverlayPresenter(controller, []))
    service.set_commands("qcad", {"op": "cad_commands", "labels": {"CircleCR": "Center, Radius"}, "toolbar": {}})
    assert service.catalogs["qcad"]["CircleCR"] == "Circle: Center, Radius"


@pytest.mark.skipif(shutil.which("qcad") is None, reason="QCAD is not installed")
def test_plugin_in_a_real_qcad():
    sys.path.insert(0, str(TOOLS))
    try:
        import qcad_smoke
    finally:
        sys.path.remove(str(TOOLS))
    received, dock, output = qcad_smoke.run(shutil.which("qcad"))
    assert qcad_smoke.check(received, dock) == [], output[-2000:]
