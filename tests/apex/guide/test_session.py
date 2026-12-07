from apex.guide.plan import Expect, GuidePlan, GuideStep, Region
from apex.guide.session import GuideSession
from cangi.schema import Event


def make():
    steps = (
        GuideStep("one", tool="Sketcher_CreateLine", region=Region("sketch", (0, 0, 0), 5, "start"),
                  expect=Expect("object_modified", "sketch")),
        GuideStep("two"),
    )
    return GuideSession(GuidePlan("Cube", steps), "freecad")


def test_navigation_bounds():
    s = make()
    assert not s.back()
    assert s.advance() and s.index == 1
    assert not s.advance() and s.index == 1
    assert s.back() and s.index == 0


def test_overlay_steps_for_full_step():
    steps = {x.id: x for x in make().overlay_steps()}
    assert set(steps) == {"guide:panel", "guide:tool", "guide:region"}
    assert steps["guide:panel"].payload["lines"] == ["Step 1/2", "one"]
    assert steps["guide:tool"].payload == {"tool": "Sketcher_CreateLine", "subtle": False}
    assert steps["guide:region"].payload["radius"] == 5 and steps["guide:region"].payload["space"] == "sketch"
    assert all(x.lifetime_s == float("inf") for x in steps.values())


def test_overlay_steps_for_plain_step():
    s = make()
    s.advance()
    assert [x.id for x in s.overlay_steps()] == ["guide:panel"]


def test_matches_event():
    s = make()
    assert s.matches(Event(1, "freecad", "object_modified", "S", "sketch"))
    assert not s.matches(Event(1, "freecad", "object_modified", "S", "body"))
    assert not s.matches(Event(1, "freecad", "object_created", "S", "sketch"))
    assert not s.matches(Event(1, "autocad", "object_modified", "S", "sketch"))
    s.advance()
    assert not s.matches(Event(1, "freecad", "object_modified", "S", "sketch"))


MS = 1_000_000


def constraint_steps(n):
    steps = tuple(GuideStep("step %d" % i, expect=Expect("constraint_added")) for i in range(n))
    return GuideSession(GuidePlan("Plate", steps), "freecad")


def run(session, times_ms):
    done = []
    for t in times_ms:
        if session.completes(Event(t * MS, "freecad", "constraint_added", "Sketch", "coincident")):
            done.append(t)
            session.advance()
    return done


def test_one_action_finishes_one_step_not_the_rest_of_its_burst():
    # a rectangle: 8 events a few ms apart, then the user's next action a second later
    s = constraint_steps(5)
    assert run(s, [1000, 1005, 1010, 1020, 1040, 1080, 1100, 1130]) == [1000]
    assert s.index == 1
    assert run(s, [2500, 2504]) == [2500] and s.index == 2


def test_a_burst_that_never_stops_cannot_block_steps_for_ever():
    s = constraint_steps(5)
    assert run(s, list(range(1000, 4000, 100))) == [1000, 3000]


def test_other_platforms_events_are_ignored():
    s = make()
    assert not s.completes(Event(1, "autocad", "object_modified", "Sketch", "sketch"))
    assert s.completes(Event(1, "freecad", "object_modified", "Sketch", "sketch"))
