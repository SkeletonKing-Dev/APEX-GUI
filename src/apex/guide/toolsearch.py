"""Which tools the model sees for one question: the core tools always, plus the best matches.

FreeCAD has hundreds of toolbar commands across its workbenches (data/freecad_commands.json, plus the
user's own buttons from the plugin's live list). All of them in every prompt would make it huge, so
the prompt gets:
  - the core tools (Part Design, Sketcher, Part, general commands, the workbench drop-down), always;
  - up to DEFAULT_TOOLS more, retrieved for the question the way the knowledge base retrieves passages:
      1. tools named by the knowledge passages retrieved for the question (passage.commands), exact;
      2. BM25 over each tool's label, tooltip, workbench and toolbar, with the question expanded by a
         small synonym list ("hole" -> pocket, hole) and the current workbench;
  - the names of all workbenches, so the model knows what exists.
A tool the model uses that was not shown is still accepted when it is a real command (the plan is
validated against the full list), so retrieval only limits what the model is told, not what works.

Evaluated by `apex rag eval-tools` (eval/tool_queries.json): is a wanted tool in the prompt?
"""
import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Set

from apex.rag.bm25 import BM25

DEFAULT_TOOLS = 30   # retrieved tools per question on top of the core tools; change here if needed

# Learner words -> FreeCAD words. Hand-written, like the curated corpus: a development set.
SYNONYMS = {
    "hole": "pocket hole drill", "holes": "pocket hole drill", "drill": "hole",
    "extrude": "pad extrude extrusion", "extrusion": "pad extrude", "raise": "pad",
    "cut": "pocket cut subtract", "subtract": "cut pocket", "remove": "pocket cut",
    "round": "fillet", "rounded": "fillet", "bevel": "chamfer", "slope": "draft",
    "mirror": "mirror mirrored symmetric", "copy": "array pattern clone", "repeat": "array pattern",
    "pattern": "linear polar pattern array", "array": "array pattern",
    "revolve": "revolution revolve", "spin": "revolution", "rotate": "rotate revolution",
    "sweep": "pipe sweep", "loft": "loft", "shell": "thickness", "hollow": "thickness",
    "dimension": "dimension distance", "measure": "measure distance dimension",
    "text": "shape string text annotation", "label": "annotation text",
    "drawing": "techdraw page view", "2d": "techdraw page view draft", "blueprint": "techdraw page view",
    "assemble": "assembly joint", "assembly": "assembly joint", "joint": "joint assembly",
    "stress": "fem analysis", "simulate": "fem analysis solver", "simulation": "fem analysis solver",
    "machining": "cam job path", "gcode": "cam job post", "cnc": "cam job",
    "wall": "wall", "window": "window", "door": "door", "roof": "roof", "stairs": "stairs",
    "table": "spreadsheet", "spreadsheet": "spreadsheet", "parameter": "spreadsheet",
    "offset": "offset", "trim": "trim", "split": "split", "join": "join fuse union",
    "merge": "fuse union", "combine": "fuse union", "union": "fuse union", "intersect": "common intersection",
    "polygon": "polygon", "triangle": "triangle polygon", "square": "square rectangle",
}

_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")


@dataclass(frozen=True)
class Pick:
    tool: str
    reason: str   # "passage" or "search"


def _words_of_id(tool: str) -> str:
    return " ".join(_CAMEL.sub(" ", part) for part in tool.split("_"))


def expand(question: str) -> str:
    words = re.findall(r"[a-z0-9]+", question.lower())
    return " ".join([question] + [SYNONYMS[w] for w in words if w in SYNONYMS])


class ToolIndex:
    def __init__(self, tools: Dict[str, Dict], workbench_names: Dict[str, str]):
        """tools: {id: {"label", "tip", "toolbar", "workbenches"}}; workbench_names: {id: "Part Design"}."""
        self.ids = list(tools)
        self.workbench_names = workbench_names
        docs = []
        for tool in self.ids:
            info = tools[tool]
            wbs = " ".join(workbench_names.get(w, w) for w in info.get("workbenches") or [])
            label = info.get("label", "")
            # The label twice: it is what the learner sees and says.
            docs.append(" ".join((label, label, info.get("tip", ""), wbs, info.get("toolbar", ""), _words_of_id(tool))))
        self._bm25 = BM25(docs)

    def select(self, question: str, passages: Sequence = (), workbench: str = "", k: int = DEFAULT_TOOLS,
               exclude: Iterable[str] = ()) -> List[Pick]:
        """Up to k tools for the question, not counting those in exclude (the core tools)."""
        skip: Set[str] = set(exclude)
        known = set(self.ids)
        picks: List[Pick] = []
        for passage in passages:
            for tool in getattr(passage, "commands", []) or []:
                if tool in known and tool not in skip and len(picks) < k:
                    picks.append(Pick(tool, "passage"))
                    skip.add(tool)
        if len(picks) >= k:
            return picks
        query = expand(question)
        if workbench:
            query += " " + self.workbench_names.get(workbench, workbench)
        for index, score in self._bm25.top(query, len(self.ids)):
            if score <= 0 or len(picks) >= k:
                break
            tool = self.ids[index]
            if tool not in skip:
                picks.append(Pick(tool, "search"))
                skip.add(tool)
        return picks


def prompt_tools(catalog: Dict[str, str], core: Set[str], picks: Sequence[Pick]) -> Dict[str, str]:
    """The tools to list in the prompt: core first, then the picks, as {id: label}."""
    out = {k: v for k, v in catalog.items() if k in core}
    for p in picks:
        if p.tool in catalog:
            out[p.tool] = catalog[p.tool]
    return out


def describe(picks: Sequence[Pick]) -> str:
    return ", ".join("%s (%s)" % (p.tool, p.reason) for p in picks) or "none"


def workbench_of(tool: str, tools: Dict[str, Dict]) -> Optional[str]:
    wbs = (tools.get(tool) or {}).get("workbenches") or []
    return wbs[0] if wbs else None


__all__ = ["DEFAULT_TOOLS", "Pick", "ToolIndex", "expand", "prompt_tools", "describe", "workbench_of"]
