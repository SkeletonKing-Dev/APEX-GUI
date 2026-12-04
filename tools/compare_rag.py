"""Compare guide plans with and without the local knowledge base (RAG), same model and prompts.

    uv run python tools/compare_rag.py [--model qwen3.5:4b] [--out docs/evidence/rag-guide-comparison.md]

Uses the real guide request path (prompts, plan validation, retry) against a local Ollama model.
Reports time, steps, and how many steps name a valid toolbar command; writes every plan to a
Markdown file so a person can judge accuracy (the numbers alone do not show hallucinated UI).
"""
import argparse
import os
import time
from pathlib import Path

from apex.guide.llm import LLMConfig, LLMError, OpenAICompatClient
from apex.guide.plan import PlanError
from apex.guide.service import GuideService
from apex.rag import KnowledgeBase
from apex.rag.embed import OllamaEmbedder

PROMPTS = [
    "Make an 80 by 50 mm plate with a 10 mm hole that stays centred when I change the width.",
    "How do I put a hole exactly 40 mm from the left edge of my rectangle?",
    "My sketch says under constrained, how do I fix it?",
]


class NoUI:
    def show_guide(self, steps): pass
    def clear_guide(self): pass
    def refresh(self, status=None): pass


def run(service, prompt):
    t = time.perf_counter()
    try:
        plan, sources = service._request_plan("freecad", prompt, [])
    except (LLMError, PlanError) as exc:
        return {"error": str(exc), "seconds": time.perf_counter() - t}
    steps = plan.steps
    return {"seconds": time.perf_counter() - t, "title": plan.title, "steps": steps,
            "tools": sum(1 for s in steps if s.tool), "sources": [s["title"] for s in sources]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.environ.get("APEX_LOCAL_LLM_MODEL", "qwen3.5:4b"))
    ap.add_argument("--out", default="docs/evidence/rag-guide-comparison.md")
    args = ap.parse_args()
    os.environ["APEX_LOCAL_LLM_MODEL"] = args.model
    client = OpenAICompatClient(LLMConfig.local())
    kb = KnowledgeBase.load(OllamaEmbedder())
    plain = GuideService(client, NoUI(), NoUI())
    grounded = GuideService(client, NoUI(), NoUI(), knowledge=kb)
    lines = ["# Guide plans with and without RAG", "",
             "Model `%s` on Ollama (local), retrieval `%s` over %d documents. Same prompts, same validation."
             % (args.model, kb.describe()["mode"], kb.describe()["documents"]), ""]
    table = ["| Prompt | RAG | Time (s) | Steps | Steps with a valid tool |", "|---|---|---|---|---|"]
    for i, prompt in enumerate(PROMPTS, 1):
        for label, service in (("off", plain), ("on", grounded)):
            r = run(service, prompt)
            print("prompt %d, RAG %s: %s" % (i, label, r.get("error") or "%.1f s, %d steps" % (r["seconds"], len(r["steps"]))))
            if "error" in r:
                table.append("| %d | %s | %.1f | error: %s | |" % (i, label, r["seconds"], r["error"]))
                lines += ["## Prompt %d, RAG %s" % (i, label), "", "> " + prompt, "", "Error: " + r["error"], ""]
                continue
            table.append("| %d | %s | %.1f | %d | %d of %d |" % (i, label, r["seconds"], len(r["steps"]), r["tools"], len(r["steps"])))
            lines += ["## Prompt %d, RAG %s: %s" % (i, label, r["title"]), "", "> " + prompt, ""]
            lines += ["%d. %s%s" % (n, s.instruction, " `%s`" % s.tool if s.tool else "") for n, s in enumerate(r["steps"], 1)]
            if r["sources"]:
                lines += ["", "Sources: " + "; ".join(r["sources"])]
            lines.append("")
    text = "\n".join(lines[:4] + table + [""] + lines[4:])
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(text + "\n")
    print("\n".join(table))
    print("written to %s" % args.out)


if __name__ == "__main__":
    main()
