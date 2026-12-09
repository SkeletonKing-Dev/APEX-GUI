"""Knowledge documents: Markdown files with a small header, split into passages by heading.

    ---
    title: Constrain horizontal distance
    platform: freecad            (freecad | qcad | autocad | apex | any; apex = FreeCAD dock only)
    source: curated              (curated | FreeCAD wiki: <page>)
    url: https://...             (optional)
    commands: Sketcher_ConstrainDistanceX, Sketcher_Dimension   (optional)
    ---
    Text. "## Heading" starts a new passage within the same document.

Curated documents ship in apex/rag/corpus/. Imported wiki pages go to the user data folder
(see paths.py) so the repository only carries what the team wrote and reviewed.
"""
import hashlib
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List

CURATED = Path(__file__).with_name("corpus")
MAX_CHARS = 1200


@dataclass
class Passage:
    id: str              # "<doc>#<n>"
    doc: str             # document id (file stem, with its folder)
    title: str           # document title, plus the section heading when there is one
    text: str
    platform: str = "any"
    source: str = "curated"
    url: str = ""
    commands: List[str] = field(default_factory=list)
    score: float = 0.0

    def search_text(self) -> str:
        return "%s\n%s\n%s" % (self.title, " ".join(self.commands), self.text)

    def citation(self) -> Dict:
        snippet = self.text if len(self.text) <= 220 else self.text[:217].rsplit(" ", 1)[0] + "..."
        return {"id": self.id, "doc": self.doc, "title": self.title, "source": self.source, "url": self.url,
                "snippet": snippet, "score": round(self.score, 4)}

    def to_dict(self) -> Dict:
        return asdict(self)


def parse(text: str):
    meta, body = {}, text
    m = re.match(r"---\s*\n(.*?)\n---\s*\n", text, re.DOTALL)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip().lower()] = v.strip()
        body = text[m.end():]
    return meta, body.strip()


def _split_long(text: str) -> List[str]:
    if len(text) <= MAX_CHARS:
        return [text]
    out, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        if cur and len(cur) + len(para) > MAX_CHARS:
            out.append(cur.strip())
            cur = ""
        cur += para + "\n\n"
    if cur.strip():
        out.append(cur.strip())
    return out


def passages_of(doc_id: str, text: str) -> List[Passage]:
    meta, body = parse(text)
    title = meta.get("title") or doc_id
    commands = [c.strip() for c in meta.get("commands", "").split(",") if c.strip()]
    sections = re.split(r"^##\s+(.+)$", body, flags=re.MULTILINE)
    chunks = [(title, sections[0].strip())]
    for i in range(1, len(sections), 2):
        chunks.append(("%s: %s" % (title, sections[i].strip()), sections[i + 1].strip()))
    out = []
    for heading, chunk in chunks:
        for piece in _split_long(chunk) if chunk else []:
            out.append(Passage("%s#%d" % (doc_id, len(out)), doc_id, heading, piece,
                               meta.get("platform", "any"), meta.get("source", "curated"),
                               meta.get("url", ""), commands))
    return out


def load_corpus(folders: Iterable[Path] = (CURATED,)) -> List[Passage]:
    passages = []
    for folder in folders:
        folder = Path(folder)
        if not folder.is_dir():
            continue
        for path in sorted(folder.rglob("*.md")):
            doc_id = path.relative_to(folder).with_suffix("").as_posix()
            passages.extend(passages_of(doc_id, path.read_text(encoding="utf-8")))
    return passages


def digest(passages: List[Passage]) -> str:
    h = hashlib.sha1()
    for p in passages:
        h.update(p.id.encode())
        h.update(p.search_text().encode())
    return h.hexdigest()[:16]
