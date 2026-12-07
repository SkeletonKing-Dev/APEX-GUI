"""Tools for the guide prompt: core always, the rest retrieved per question (RAG-style)."""
from types import SimpleNamespace as NS

from apex.guide import catalog, tooleval, toolsearch
from apex.guide.toolsearch import Pick, ToolIndex, expand, prompt_tools

TOOLS = {
    "A_Pocket": {"label": "Pocket", "tip": "Cuts material from the body", "toolbar": "Modeling", "workbenches": ["AWb"]},
    "D_Line": {"label": "Line", "tip": "Creates a 2-point line", "toolbar": "Drafting", "workbenches": ["DraftWb"]},
    "T_Page": {"label": "Default Page", "tip": "Creates a new drawing page", "toolbar": "Pages", "workbenches": ["TechWb"]},
    "T_Dim": {"label": "Diameter Dimension", "tip": "Inserts a diameter dimension", "toolbar": "Dims",
              "workbenches": ["TechWb"]},
}
NAMES = {"AWb": "Part Design", "DraftWb": "Draft", "TechWb": "TechDraw"}


def test_synonyms_bridge_learner_words():
    assert "pocket" in expand("make a hole") and "techdraw" in expand("2d drawing")


def test_search_finds_tools_by_label_tip_and_workbench():
    index = ToolIndex(TOOLS, NAMES)
    picks = index.select("put the diameter on my techdraw page", k=2)
    assert {p.tool for p in picks} == {"T_Dim", "T_Page"} and all(p.reason == "search" for p in picks)


def test_passage_commands_come_first_and_core_is_excluded():
    index = ToolIndex(TOOLS, NAMES)
    passages = [NS(commands=["D_Line", "Unknown_Tool"]), NS(commands=["A_Pocket"])]
    picks = index.select("cut a hole", passages, k=3, exclude={"A_Pocket"})
    assert picks[0] == Pick("D_Line", "passage") and "A_Pocket" not in [p.tool for p in picks]


def test_k_limits_the_retrieved_tools():
    assert len(ToolIndex(TOOLS, NAMES).select("line page dimension pocket", k=1)) == 1


def test_prompt_holds_core_then_picks():
    labels = {k: v["label"] for k, v in TOOLS.items()}
    shown = prompt_tools(labels, {"A_Pocket"}, [Pick("T_Page", "search"), Pick("Gone_Tool", "search")])
    assert list(shown) == ["A_Pocket", "T_Page"]


def test_real_list_core_and_retrieval_meet_the_target():
    core = catalog.CORE["freecad"]
    assert "PartDesign_Body" in core and "Sketcher_CreateTriangle" in core and "Draft_Line" not in core
    assert len(catalog.FREECAD) > 500
    result = tooleval.evaluate(tooleval.load_queries())
    assert tooleval.best(result)["retrieval_hit"] >= tooleval.TARGET
    assert toolsearch.DEFAULT_TOOLS == result["k"]
