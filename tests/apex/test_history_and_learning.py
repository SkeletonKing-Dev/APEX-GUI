from apex.guide.chat import MAX_TURNS
from apex.history import ChatHistory
from apex.learning import BY_ID, SKILLS, SkillProgress


def test_history_preserves_full_chat_beyond_live_window(tmp_path):
    filename = tmp_path / "history.sqlite3"
    history = ChatHistory(filename)
    turns = [{"id": index, "role": "user", "text": f"CAD prompt {index}"} for index in range(1, 42)]
    key = history.save(None, turns[:MAX_TURNS])
    assert history.save(key, turns[-MAX_TURNS:]) == key

    reopened = ChatHistory(filename)
    other = reopened.save(None, [{"id": 1, "role": "user", "text": "A separate chat"}])
    assert reopened.turns(key) == turns
    assert [row[0] for row in reopened.conversations("CAD prompt 1")] == [key]
    reopened.delete(key)
    assert reopened.turns(key) == []
    assert reopened.save(key, turns) is None
    assert [row[0] for row in reopened.conversations()] == [other]


def test_skill_prerequisites_require_both_branches_and_survive_reload():
    progress = SkillProgress()
    assert progress.status("workspace") == "Available"
    assert progress.status("capstone") == "Locked"
    assert not progress.set_task("capstone", 0, True)
    assert not progress.set_task("workspace", 100, True)

    def complete(key):
        for index in range(len(BY_ID[key].tasks)):
            assert progress.set_task(key, index, True)

    for key in ("workspace", "sketch", "dimensions", "constraints", "solid", "parametric"):
        complete(key)
    assert progress.status("capstone") == "Locked"
    complete("pocket")
    assert progress.status("capstone") == "Available"
    complete("capstone")

    reloaded = SkillProgress(progress.completed)
    assert all(reloaded.status(skill.id) == "Complete" for skill in SKILLS)
    assert reloaded.set_task("workspace", 1, False)
    assert reloaded.status("capstone") == "Locked"
    assert reloaded.set_task("workspace", 1, True)
    assert reloaded.status("capstone") == "Complete"


def test_every_skill_has_a_guide_with_valid_freecad_tools():
    from apex.guide.catalog import CATALOGS
    from apex.lessons import STEPS, lesson_plan

    assert set(STEPS) == set(BY_ID)
    for skill in SKILLS:
        plan = lesson_plan(skill.id)
        assert len(plan.steps) >= len(skill.tasks)
        assert all(step.instruction.strip() and step.expect is None for step in plan.steps)
        assert all(step.tool is None or step.tool in CATALOGS["freecad"] for step in plan.steps)


def test_lesson_completion_unlocks_dependents():
    progress = SkillProgress()
    assert not progress.finish_lesson("sketch")
    assert progress.finish_lesson("workspace")
    assert progress.status("workspace") == "Complete"
    assert progress.status("sketch") == "Available"
