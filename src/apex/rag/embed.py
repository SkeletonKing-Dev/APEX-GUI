"""Text embeddings from a local Ollama server (POST /api/embed). Standard library only."""
import json
import math
import urllib.error
import urllib.request
from typing import List, Sequence

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "nomic-embed-text"
# nomic-embed-text expects task prefixes; other models ignore them harmlessly.
DOC_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "


class EmbedError(Exception):
    pass


class OllamaEmbedder:
    def __init__(self, model: str = DEFAULT_MODEL, url: str = DEFAULT_URL, timeout_s: float = 60.0,
                 batch: int = 32):
        self.model, self.url, self.timeout_s, self.batch = model, url.rstrip("/"), timeout_s, batch
        self.prefixes = "nomic" in model

    @property
    def name(self) -> str:
        return "ollama:" + self.model

    def _post(self, inputs: List[str]) -> List[List[float]]:
        req = urllib.request.Request(self.url + "/api/embed",
                                     data=json.dumps({"model": self.model, "input": inputs}).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
                data = json.loads(r.read())
        except urllib.error.HTTPError as exc:
            raise EmbedError("embedding model %s: HTTP %d (is it pulled? ollama pull %s)"
                             % (self.model, exc.code, self.model)) from exc
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise EmbedError("cannot reach Ollama at %s: %s" % (self.url, getattr(exc, "reason", exc))) from exc
        vecs = data.get("embeddings")
        if not isinstance(vecs, list) or len(vecs) != len(inputs):
            raise EmbedError("unexpected embedding response")
        return [normalize(v) for v in vecs]

    def documents(self, texts: Sequence[str]) -> List[List[float]]:
        out = []
        for i in range(0, len(texts), self.batch):
            chunk = [(DOC_PREFIX if self.prefixes else "") + t for t in texts[i:i + self.batch]]
            out.extend(self._post(chunk))
        return out

    def query(self, text: str) -> List[float]:
        return self._post([(QUERY_PREFIX if self.prefixes else "") + text])[0]


def normalize(v: Sequence[float]) -> List[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(x * y for x, y in zip(a, b))
