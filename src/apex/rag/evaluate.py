"""Retrieval evaluation: MRR@3 and recall@3 per retrieval mode, at document level.

The report's target for contextual RAG is MRR >= 0.85 within the top 3. Queries are in
eval/queries.json (team-written, learner wording). A hit is any relevant document in the top 3.
An imported wiki page also counts when it documents a command of a relevant curated document
(for example the Sketcher_ConstrainSymmetric page for a question answered by freecad/symmetric).
Each query is ranked for its platform ("platform", default freecad), as the guide does in the app.
"""
import json
import time
from pathlib import Path
from typing import Dict, List

QUERIES = Path(__file__).with_name("eval") / "queries.json"
TARGET_MRR = 0.85
K = 3
DEFAULT_PLATFORM = "freecad"


def load_queries(path=QUERIES) -> List[Dict]:
    return json.loads(Path(path).read_text())["queries"]


def _judge(kb):
    commands, wiki = {}, {}
    for p in kb.passages:
        commands.setdefault(p.doc, set()).update(p.commands)
        if p.source.startswith("FreeCAD wiki"):
            wiki[p.doc] = set(p.commands)

    def relevant(doc: str, wanted: List[str]) -> bool:
        if doc in wanted:
            return True
        cmds = wiki.get(doc)
        return bool(cmds) and any(cmds & commands.get(w, set()) for w in wanted)
    return relevant


def evaluate(kb, queries: List[Dict], modes=("bm25", "vector", "hybrid"), k: int = K) -> Dict:
    out = {"k": k, "n": len(queries), "target_mrr": TARGET_MRR, "modes": {}, "corpus": kb.describe()}
    relevant = _judge(kb)
    for mode in modes:
        if mode != "bm25" and kb.vectors is None:
            out["modes"][mode] = {"skipped": kb.vector_error or "no vectors"}
            continue
        rr, hits, misses, t = [], 0, [], time.perf_counter()
        for item in queries:
            docs = []
            for p in kb.ranked(item["q"], platform=item.get("platform", DEFAULT_PLATFORM), mode=mode):
                if p.doc not in docs:
                    docs.append(p.doc)
                if len(docs) == k:
                    break
            rank = next((i + 1 for i, d in enumerate(docs) if relevant(d, item["relevant"])), None)
            rr.append(1.0 / rank if rank else 0.0)
            hits += rank is not None
            if rank != 1:
                misses.append({"q": item["q"], "got": docs, "want": item["relevant"]})
        n = max(len(queries), 1)
        out["modes"][mode] = {"mrr": round(sum(rr) / n, 3), "recall": round(hits / n, 3),
                              "ms_per_query": round((time.perf_counter() - t) * 1000 / n, 1),
                              "not_first": misses}
    return out


def report(result: Dict) -> str:
    c = result.get("corpus", {})
    lines = ["Retrieval evaluation: %d queries, MRR@%d and recall@%d (target MRR >= %.2f)"
             % (result["n"], result["k"], result["k"], result["target_mrr"]),
             "Corpus: %s documents (%s from the FreeCAD wiki), %s passages; embeddings: %s"
             % (c.get("documents"), c.get("wiki_documents"), c.get("passages"), c.get("embedder") or "none"),
             "Queries and curated corpus are written by the team, so this is a development set.", ""]
    for mode, r in result["modes"].items():
        if "skipped" in r:
            lines.append("%-7s skipped: %s" % (mode, r["skipped"]))
            continue
        ok = "meets target" if r["mrr"] >= result["target_mrr"] else "below target"
        lines.append("%-7s MRR %.3f  recall %.3f  %5.1f ms/query  %s"
                     % (mode, r["mrr"], r["recall"], r["ms_per_query"], ok))
    best = max((m for m in result["modes"] if "mrr" in result["modes"][m]),
               key=lambda m: result["modes"][m]["mrr"], default=None)
    if best:
        misses = result["modes"][best]["not_first"]
        lines += ["", "%s: %d queries where the first result was not relevant:" % (best, len(misses))]
        lines += ["  %s -> %s (want %s)" % (m["q"], ", ".join(m["got"]) or "nothing", " or ".join(m["want"]))
                  for m in misses]
    return "\n".join(lines)
