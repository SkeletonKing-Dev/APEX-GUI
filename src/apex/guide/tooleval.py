"""Evaluation of tool retrieval for the guide prompt (`apex rag eval-tools`).

For each question in eval/tool_queries.json: is a wanted tool in the prompt (core tools plus the
retrieved ones)? Reported with and without the knowledge base's passages, for questions whose wanted
tools are all outside the core (where retrieval matters) and overall, with the prompt size.
"""
import json
from pathlib import Path
from typing import Dict, List, Optional

from . import catalog, toolsearch

QUERIES = Path(__file__).with_name("eval") / "tool_queries.json"
TARGET = 0.85   # hit rate for questions that need a non-core tool


def load_queries(path=QUERIES) -> List[Dict]:
    return json.loads(Path(path).read_text())["queries"]


def evaluate(queries: List[Dict], k: int = toolsearch.DEFAULT_TOOLS, kb=None, platform: str = "freecad") -> Dict:
    tools = catalog.TOOLS[platform]
    labels = catalog.CATALOGS[platform]
    core = catalog.CORE[platform]
    index = toolsearch.ToolIndex(tools, catalog.WORKBENCHES[platform])
    modes = {"search": None}
    if kb is not None:
        modes["search + passages"] = kb
    out = {"k": k, "n": len(queries), "target": TARGET, "core": len(core), "all": len(labels), "modes": {}}
    for mode, knowledge in modes.items():
        rows, sizes = [], []
        for q in queries:
            passages = knowledge.search(q["q"], platform) if knowledge is not None else []
            picks = index.select(q["q"], passages, k=k, exclude=core)
            shown = toolsearch.prompt_tools(labels, core | {catalog.WORKBENCH_SELECTOR}, picks)
            sizes.append(len(catalog.tools_text(shown)))
            needs_retrieval = not any(w in core for w in q["want"])
            rank = next((i + 1 for i, p in enumerate(picks) if p.tool in q["want"]), None)
            rows.append({"q": q["q"], "hit": any(w in shown for w in q["want"]), "retrieval": needs_retrieval,
                         "rank": rank, "picked": [p.tool for p in picks[:5]]})
        retrieval = [r for r in rows if r["retrieval"]]
        out["modes"][mode] = {
            "hit": sum(r["hit"] for r in rows) / len(rows),
            "retrieval_n": len(retrieval),
            "retrieval_hit": sum(r["hit"] for r in retrieval) / max(1, len(retrieval)),
            "mean_rank": _mean([r["rank"] for r in retrieval if r["rank"]]),
            "prompt_chars": int(sum(sizes) / len(sizes)),
            "misses": [r for r in rows if not r["hit"]],
        }
    return out


def _mean(values: List[int]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def best(result: Dict) -> Dict:
    return max(result["modes"].values(), key=lambda m: m["retrieval_hit"])


def report(result: Dict) -> str:
    lines = ["Tool retrieval for the guide prompt: %d questions; %d core tools always shown of %d, plus up to %d "
             "retrieved" % (result["n"], result["core"], result["all"], result["k"]),
             "target: a wanted tool in the prompt for >= %.0f%% of the questions that need a non-core tool"
             % (100 * result["target"]), ""]
    lines.append("%-20s %10s %22s %10s %13s" % ("mode", "hit (all)", "hit (needs retrieval)", "mean rank",
                                                "prompt chars"))
    for mode, m in result["modes"].items():
        rank = "%.1f" % m["mean_rank"] if m["mean_rank"] else "-"
        lines.append("%-20s %9.0f%% %17.0f%% (%d) %10s %13d" % (mode, 100 * m["hit"], 100 * m["retrieval_hit"],
                                                              m["retrieval_n"], rank, m["prompt_chars"]))
    for mode, m in result["modes"].items():
        for miss in m["misses"]:
            lines.append("  miss (%s): %s -> %s" % (mode, miss["q"], ", ".join(miss["picked"]) or "nothing"))
    lines.append("")
    lines.append("Development set: the synonym list in apex/guide/toolsearch.py was written alongside these questions.")
    return "\n".join(lines)
