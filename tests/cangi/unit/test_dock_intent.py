from cangi_freecad.intent import AUTO, Echo, describe, intent_message, measured_offset, selection

VIEW = {"declared": None, "inferred_warnings": True, "headline": "Inferred: holes stay centred (91%)",
        "holes": [{"target": "g4", "label": "hole g4", "source": "inferred", "status": "resolved",
                   "text": "stay centred", "p": 0.91, "offset_left_mm": 40.0, "offset_right_mm": 40.0}]}


def test_messages():
    assert intent_message(AUTO, 10) == {"action": "clear_intent"}
    assert intent_message("centered_between_sides", 10) == {
        "action": "intent", "relation": "centered_between_sides", "source": "learner"}
    assert intent_message("fixed_offset_from_right", 12)["distance_mm"] == 12.0


def test_selection_follows_the_declaration():
    assert selection(VIEW) == (AUTO, None)
    declared = dict(VIEW, declared={"relation": "fixed_offset_from_left", "distance_mm": 40.0})
    assert selection(declared) == ("fixed_offset_from_left", 40.0)
    assert selection(None) == (AUTO, None)


def test_measured_offset_prefills_the_distance():
    assert measured_offset(VIEW, "fixed_offset_from_left") == 40.0
    assert measured_offset(VIEW, "centered_between_sides") is None
    assert measured_offset({"holes": []}, "fixed_offset_from_right") is None


def test_describe_shows_inferred_intent_and_confidence():
    head, rows = describe(VIEW)
    assert head == ["Inferred: holes stay centred (91%)  (experimental)"]
    assert rows[0]["detail"] == "inferred · 91%" and rows[0]["text"] == "stay centred"
    assert describe(None)[1] == []
    unsure = dict(VIEW, headline="Inferred: unsure, set the intent to check",
                  holes=[dict(VIEW["holes"][0], status="ambiguous", text="unsure")])
    assert describe(unsure)[0] == ["Inferred: unsure, set the intent to check"]


def test_echo_ignores_stale_views_briefly():
    now = [0.0]
    echo = Echo(lambda: now[0], window_s=2.0)
    echo.sent("centered_between_sides")
    assert not echo.accept(AUTO)                      # an older frame still shows Auto
    assert echo.accept("centered_between_sides")      # the brain confirmed
    assert echo.accept(AUTO)                          # later changes (e.g. from the dashboard) apply
    echo.sent("free_position")
    now[0] = 3.0
    assert echo.accept(AUTO)                          # no confirmation in time: trust the brain
