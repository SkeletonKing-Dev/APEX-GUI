import json

import pytest

from apex.rag import KnowledgeBase
from apex.rag.bm25 import BM25, tokens
from apex.rag.corpus import CURATED, load_corpus, passages_of
from apex.rag.embed import EmbedError
from apex.rag.evaluate import evaluate, load_queries, report
from apex.rag.wiki import document, import_pages, wikitext_to_markdown

DOC = """---
title: Pad
platform: freecad
commands: PartDesign_Pad
---
Intro text.

## Usage
Select the sketch and click Pad.
"""


def test_documents_split_into_passages_by_heading():
    ps = passages_of("freecad/pad", DOC)
    assert [p.id for p in ps] == ["freecad/pad#0", "freecad/pad#1"]
    assert ps[1].title == "Pad: Usage" and ps[1].commands == ["PartDesign_Pad"]
    assert ps[0].citation()["snippet"] == "Intro text."


def test_tokens_split_command_ids_and_drop_stopwords():
    assert tokens("How do I use Sketcher_ConstrainSymmetric?") == ["use",
        "sketcher_constrainsymmetric", "sketcher", "constrainsymmetric"]


def test_bm25_ranks_the_matching_text_first():
    bm = BM25(["draw a circle", "extrude a sketch with pad", "round edges with fillet"])
    assert bm.top("pad the sketch", 1)[0][0] == 1


class FakeEmbedder:
    """Bag-of-letters vectors: deterministic and good enough to rank similar strings."""
    name = "fake"

    def __init__(self, fail=False):
        self.fail = fail
        self.calls = 0

    def _vec(self, text):
        v = [text.lower().count(c) for c in "abcdefghijklmnopqrstuvwxyz"]
        n = sum(x * x for x in v) ** 0.5 or 1
        return [x / n for x in v]

    def documents(self, texts):
        self.calls += 1
        if self.fail:
            raise EmbedError("down")
        return [self._vec(t) for t in texts]

    def query(self, text):
        return self._vec(text)


def test_curated_corpus_loads_and_answers_a_design_intent_question():
    kb = KnowledgeBase(load_corpus([CURATED]), mode="bm25")
    hits = kb.search("make the hole stay centred when the width changes", "freecad")
    assert "apex/centred-hole" in [p.doc for p in hits]
    assert len({p.doc for p in hits}) == len(hits)          # one passage per document


def test_vectors_are_cached_and_rebuilt_when_the_corpus_changes(tmp_path):
    cache = tmp_path / "index.json"
    emb = FakeEmbedder()
    kb = KnowledgeBase(passages_of("a", DOC), emb, cache=cache)
    assert kb.ensure_vectors() and cache.exists() and emb.calls == 1
    again = KnowledgeBase(passages_of("a", DOC), emb, cache=cache)
    assert again.ensure_vectors() and emb.calls == 1          # read from the cache
    changed = KnowledgeBase(passages_of("a", DOC + "\nmore"), emb, cache=cache)
    assert changed.ensure_vectors() and emb.calls == 2
    assert [p.doc for p in changed.ranked("pad", mode="hybrid")] == ["a", "a"]


def test_embedder_failure_falls_back_to_bm25():
    kb = KnowledgeBase(passages_of("a", DOC), FakeEmbedder(fail=True))
    assert not kb.ensure_vectors()
    assert kb.describe()["mode"] == "bm25" and "down" in kb.describe()["vector_error"]
    assert kb.search("pad")[0].doc == "a"


def test_platform_filter_keeps_apex_and_generic_passages():
    ps = passages_of("x", DOC) + passages_of("q", DOC.replace("platform: freecad", "platform: qcad"))
    kb = KnowledgeBase(ps)
    assert {p.doc for p in kb.ranked("pad", "freecad")} == {"x"}


def test_evaluation_meets_the_target_on_the_curated_corpus():
    kb = KnowledgeBase(load_corpus([CURATED]), mode="bm25")
    result = evaluate(kb, load_queries(), modes=("bm25",))
    assert result["modes"]["bm25"]["mrr"] >= 0.85
    assert "bm25" in report(result)


def test_wikitext_conversion_keeps_instructions_and_drops_markup():
    raw = """<translate><!--T:1-->
{{Docnav|[[A|B]]|[[C|D]]}}
{{GuiCommand|Name=Sketcher Symmetric|MenuLocation=Sketch → Constraints → Symmetric|Shortcut={{KEY|S}}}}
==Usage==
# Press the {{Button|[[Image:x.svg|16px]] [[Sketcher_ConstrainSymmetric|Symmetric]]}} button.
#* {{Version|1.0}}: right-click.
==Scripting==
<syntaxhighlight>code()</syntaxhighlight>
</translate>"""
    md = wikitext_to_markdown(raw)
    assert "Menu: Sketch → Constraints → Symmetric; Shortcut: S" in md
    assert "1. Press the Symmetric button." in md and "(FreeCAD 1.0 and later): right-click." in md
    assert "Docnav" not in md and "Scripting" not in md and "code()" not in md


def test_wiki_import_writes_attributed_documents(tmp_path):
    result = import_pages(["Part_Box", "Broken"], tmp_path, delay_s=0, log=lambda m: None,
                          fetcher=lambda page: (_ for _ in ()).throw(ValueError("x")) if page == "Broken"
                          else "==Usage==\nClick Box.")
    assert result["imported"] == ["Part_Box"] and result["failed"] == ["Broken"]
    text = (tmp_path / "Part_Box.md").read_text()
    assert "source: FreeCAD wiki: Part_Box" in text and "CC BY" in text and "commands: Part_Box" in text
    p = load_corpus([tmp_path])[0]
    assert p.source.startswith("FreeCAD wiki") and p.url.endswith("Part_Box")


def test_queries_file_references_existing_documents():
    docs = {p.doc for p in load_corpus([CURATED])}
    for item in load_queries():
        assert set(item["relevant"]) <= docs, item
