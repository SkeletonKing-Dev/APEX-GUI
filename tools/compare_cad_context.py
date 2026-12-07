"""Compare guide plans with and without the CAD context (open model, history, starting point).

    uv run python tools/compare_cad_context.py [--model qwen3.5:4b] [--out docs/evidence/cad-context-comparison.md]

Same local model, prompts and knowledge base (BM25) in both runs; only the context differs. "Off" is
what the guide knew before feature/cad-context: telemetry object names, which are empty when the
model was opened before APEX started. Counts the steps that re-create something the user already has
(a new document, body, sketch or rectangle) and writes every plan to Markdown for a person to judge.
"""
import argparse
import os
import time
from pathlib import Path

from apex.guide.llm import LLMConfig, LLMError, OpenAICompatClient
from apex.guide.plan import PlanError
from apex.guide.service import GuideService
from apex.rag import KnowledgeBase

PLATE = {"workbench": "PartDesignWorkbench", "active_document": "Plate", "edit": None, "selection": [],
         "documents": [{"name": "Plate", "label": "Plate", "file": "/home/learner/plate.FCStd", "objects": [
             {"name": "Body", "label": "Body", "type": "PartDesign::Body", "parent": None,
              "props": {"features": ["Sketch", "Pad"], "tip": "Pad"}},
             {"name": "Sketch", "label": "Sketch", "type": "Sketcher::SketchObject", "parent": "Body",
              "props": {"geometry": 4, "constraints": 10, "dof": 0, "fully_constrained": True,
                        "named": {"Width": 80.0, "Height": 50.0}, "on": "XY_Plane"}},
             {"name": "Pad", "label": "Pad", "type": "PartDesign::Pad", "parent": "Body",
              "props": {"Length": "10 mm", "Type": "Length", "Profile": "Sketch"}}]}]}
EMPTY = {"workbench": "StartWorkbench", "active_document": None, "edit": None, "selection": [], "documents": []}

SCENARIOS = [
    ("existing plate", PLATE, "Make my plate 15 mm thick and add a 10 mm hole in the middle."),
    ("existing plate", PLATE, "The plate is too wide, make it 60 mm."),
    ("nothing open", EMPTY, "Make an 80 by 50 mm plate that is 10 mm thick."),
]
# Steps that rebuild what the existing plate already has.
REBUILD = {"Std_New", "PartDesign_Body", "Sketcher_NewSketch", "Sketcher_CreateRectangle", "PartDesign_Pad"}


class NoUI:
    def show_guide(self, steps): pass
    def clear_guide(self): pass
    def refresh(self, status=None): pass


def run(service, prompt):
    t = time.perf_counter()
    try:
        plan, _ = service._request_plan("freecad", prompt, [])
    except (LLMError, PlanError) as exc:
        return {"error": str(exc), "seconds": time.perf_counter() - t}
    return {"seconds": time.perf_counter() - t, "title": plan.title, "steps": plan.steps,
            "rebuild": sum(1 for s in plan.steps if s.tool in REBUILD)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.environ.get("APEX_LOCAL_LLM_MODEL", "qwen3.5:4b"))
    ap.add_argument("--out", default="docs/evidence/cad-context-comparison.md")
    args = ap.parse_args()
    os.environ["APEX_LOCAL_LLM_MODEL"] = args.model
    client = OpenAICompatClient(LLMConfig.local())
    kb = KnowledgeBase.load(None, mode="bm25")
    lines = ["# Guide plans with and without the CAD context", "",
             "Model `%s` on Ollama (local), BM25 retrieval in both runs. Off: what the guide knew before "
             "(telemetry object names; empty when the model was open before APEX started). On: the full "
             "state the FreeCAD plugin sends. *Rebuild steps* use Std_New, PartDesign_Body, "
             "Sketcher_NewSketch, Sketcher_CreateRectangle or PartDesign_Pad; for the existing plate they "
             "redo work the user already has (a Pad step can still be right when it edits the Pad)."
             % args.model, ""]
    table = ["| # | Scenario | Context | Time (s) | Steps | Rebuild steps |", "|---|---|---|---|---|---|"]
    for i, (scenario, state, prompt) in enumerate(SCENARIOS, 1):
        for label in ("off", "on"):
            service = GuideService(client, NoUI(), NoUI(), knowledge=kb)
            if label == "on":
                service.context.set_state("freecad", state, "connect")
            r = run(service, prompt)
            print("%d %s, context %s: %s" % (i, scenario, label, r.get("error") or "%.1f s, %d steps, %d rebuild"
                                             % (r["seconds"], len(r["steps"]), r["rebuild"])), flush=True)
            head = "## %d. %s, context %s" % (i, scenario, label)
            if "error" in r:
                table.append("| %d | %s | %s | %.1f | error: %s | |" % (i, scenario, label, r["seconds"], r["error"]))
                lines += [head, "", "> " + prompt, "", "Error: " + r["error"], ""]
                continue
            table.append("| %d | %s | %s | %.1f | %d | %d |" % (i, scenario, label, r["seconds"], len(r["steps"]),
                                                               r["rebuild"]))
            lines += [head + ": " + r["title"], "", "> " + prompt, ""]
            lines += ["%d. %s%s" % (n, s.instruction, " `%s`" % s.tool if s.tool else "")
                      for n, s in enumerate(r["steps"], 1)]
            lines.append("")
    text = "\n".join(lines[:4] + table + [""] + lines[4:])
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(text + "\n")
    print("\n".join(table))
    print("written to %s" % args.out)


if __name__ == "__main__":
    main()
