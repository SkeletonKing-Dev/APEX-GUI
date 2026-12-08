from apex.guideapps import auto_label, guide_app


def test_auto_uses_the_connected_app_used_last():
    both = {"freecad": 10.0, "qcad": 12.5}
    assert guide_app("auto", both) == "qcad"
    assert auto_label(both) == "Auto (QCAD)"
    assert guide_app("auto", {"freecad": 3.0}) == "freecad"


def test_a_chosen_app_overrides_detection():
    assert guide_app("freecad", {"qcad": 12.5}) == "freecad"
    assert guide_app("autocad", {}) == "autocad"


def test_nothing_connected():
    assert guide_app("auto", {}) is None
    assert auto_label({}) == "Auto (no CAD app)"
