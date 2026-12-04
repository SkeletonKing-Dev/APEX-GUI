"""Okapi BM25 over passages. Pure Python, deterministic, no dependencies."""
import math
import re
from collections import Counter
from typing import Dict, List, Sequence, Tuple

STOP = set("""a an and are as at be by can do does for from has have how i in into is it its of on or so
that the their then there these this to was what when where which while who why will with you your
me my we our should would could please help want need make""".split())
TOKEN = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*")


def stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def tokens(text: str) -> List[str]:
    out = []
    for raw in TOKEN.findall(text.lower()):
        parts = [raw] + (raw.split("_") if "_" in raw else [])
        out.extend(stem(p) for p in parts if p not in STOP and len(p) > 1)
    return out


class BM25:
    def __init__(self, docs: Sequence[str], k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf: List[Counter] = [Counter(tokens(d)) for d in docs]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 0.0
        df: Dict[str, int] = Counter()
        for t in self.tf:
            df.update(t.keys())
        n = len(docs)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}

    def scores(self, query: str) -> List[float]:
        q = tokens(query)
        out = []
        for tf, length in zip(self.tf, self.len):
            s = 0.0
            for w in q:
                f = tf.get(w)
                if f:
                    s += self.idf[w] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * length / self.avg))
            out.append(s)
        return out

    def top(self, query: str, k: int) -> List[Tuple[int, float]]:
        ranked = sorted(((i, s) for i, s in enumerate(self.scores(query)) if s > 0), key=lambda x: -x[1])
        return ranked[:k]
