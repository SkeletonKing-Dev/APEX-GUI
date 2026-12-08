"""Hybrid knowledge base: BM25 plus optional embeddings, fused with reciprocal rank fusion.

The vector index is cached as JSON in the user cache folder and rebuilt when the corpus or the
embedding model changes. If the embedder is unavailable, search silently uses BM25 alone and
reports that in describe().
"""
import json
import logging
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from .bm25 import BM25
from .corpus import CURATED, Passage, digest, load_corpus
from .embed import EmbedError, dot
from .paths import cache_dir, wiki_dir

log = logging.getLogger("apex.rag")
RRF_K = 60
MODES = ("hybrid", "bm25", "vector")
# Fusion weight per source. Curated passages are reviewed by the team and written for the pinned
# FreeCAD 1.1; wiki pages describe newer development versions too, so they rank slightly lower.
SOURCE_WEIGHT = {"curated": 1.0}
WIKI_WEIGHT = 0.8


class KnowledgeBase:
    def __init__(self, passages: Sequence[Passage], embedder=None, cache: Optional[Path] = None,
                 k: int = 4, mode: str = "bm25"):
        self.passages = list(passages)
        self.embedder = embedder
        self.k = k
        self.mode = mode
        self.digest = digest(self.passages)
        self.bm25 = BM25([p.search_text() for p in self.passages])
        self.vectors: Optional[List[List[float]]] = None
        self.vector_error = "" if embedder else "no embedding model configured"
        self._cache = cache
        self._lock = threading.Lock()

    @classmethod
    def load(cls, embedder=None, folders=None, **kw) -> "KnowledgeBase":
        """Curated corpus plus imported wiki pages; vectors from the cache or built now."""
        folders = folders if folders is not None else [CURATED, wiki_dir()]
        kb = cls(load_corpus(folders), embedder, cache=cache_dir() / "rag-index.json", **kw)
        if embedder is not None:
            kb.ensure_vectors()
        return kb

    # ----- vectors ---------------------------------------------------------------------------

    def ensure_vectors(self) -> bool:
        with self._lock:
            if self.vectors is not None or self.embedder is None:
                return self.vectors is not None
            if self._read_cache():
                return True
            try:
                t = time.perf_counter()
                self.vectors = self.embedder.documents([p.search_text() for p in self.passages])
                log.info("embedded %d passages with %s in %.1f s", len(self.passages), self.embedder.name,
                         time.perf_counter() - t)
                self.vector_error = ""
                self._write_cache()
                return True
            except EmbedError as exc:
                self.vector_error = str(exc)
                log.warning("vector search off (%s); using BM25 only", exc)
                return False

    def _read_cache(self) -> bool:
        if not self._cache or not self._cache.exists():
            return False
        try:
            data = json.loads(self._cache.read_text())
        except ValueError:
            return False
        if data.get("digest") != self.digest or data.get("model") != self.embedder.name:
            return False
        self.vectors = data["vectors"]
        return True

    def _write_cache(self) -> None:
        if not self._cache:
            return
        self._cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._cache.with_suffix(".tmp")
        tmp.write_text(json.dumps({"digest": self.digest, "model": self.embedder.name,
                                   "ids": [p.id for p in self.passages], "vectors": self.vectors}))
        tmp.replace(self._cache)

    # ----- search ----------------------------------------------------------------------------

    def _eligible(self, platform: Optional[str]) -> List[int]:
        # "apex" passages describe the APEX dock and diagnostic hints, which exist only in FreeCAD.
        ok = {platform, "any"} | ({"apex"} if platform == "freecad" else set())
        return [i for i, p in enumerate(self.passages) if platform is None or p.platform in ok]

    def ranked(self, query: str, platform: Optional[str] = None, mode: Optional[str] = None,
               depth: int = 30) -> List[Passage]:
        mode = mode or self.mode
        allowed = set(self._eligible(platform))
        lists = []
        if mode in ("hybrid", "bm25"):
            lists.append([i for i, _ in self.bm25.top(query, len(self.passages)) if i in allowed][:depth])
        if mode in ("hybrid", "vector") and self.vectors is not None:
            try:
                q = self.embedder.query(query)
                sims = sorted(((i, dot(q, self.vectors[i])) for i in allowed), key=lambda x: -x[1])
                lists.append([i for i, _ in sims[:depth]])
            except EmbedError as exc:
                log.warning("query embedding failed: %s", exc)
        fused: Dict[int, float] = {}
        for ranking in lists:
            for r, i in enumerate(ranking):
                weight = SOURCE_WEIGHT.get(self.passages[i].source, WIKI_WEIGHT)
                fused[i] = fused.get(i, 0.0) + weight / (RRF_K + r + 1)
        out = []
        for i, s in sorted(fused.items(), key=lambda x: -x[1]):
            p = Passage(**{**self.passages[i].to_dict(), "score": s})
            out.append(p)
        return out

    def search(self, query: str, platform: Optional[str] = None, k: Optional[int] = None) -> List[Passage]:
        """Top passages, at most one per document so the prompt covers several topics."""
        out, seen = [], set()
        for p in self.ranked(query, platform):
            if p.doc in seen:
                continue
            seen.add(p.doc)
            out.append(p)
            if len(out) >= (k or self.k):
                break
        return out

    def describe(self) -> Dict:
        docs = {p.doc for p in self.passages}
        return {"passages": len(self.passages), "documents": len(docs),
                "wiki_documents": len({p.doc for p in self.passages if p.source.startswith("FreeCAD wiki")}),
                "mode": self.mode if self.vectors is not None or self.mode == "bm25" else "bm25",
                "embedder": self.embedder.name if self.embedder else None,
                "vector_error": self.vector_error, "digest": self.digest}
