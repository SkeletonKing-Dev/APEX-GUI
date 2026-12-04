"""Import selected FreeCAD wiki pages into the local knowledge base (apex rag import-wiki).

Pages are fetched once through the MediaWiki API, converted from wikitext to plain Markdown, and
stored in the user data folder with their URL and licence (FreeCAD wiki content is CC BY 3.0).
After that, retrieval works offline. Only the page names below are fetched; nothing about the
user or their models is sent.
"""
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .paths import wiki_dir

API = "https://wiki.freecad.org/api.php"
PAGE_URL = "https://wiki.freecad.org/"
USER_AGENT = "apex-gui-rag/0.4 (offline CAD tutor; one-time documentation import)"
LICENCE = "FreeCAD wiki, CC BY 3.0"

# Tool and concept pages only. Workbench overview pages are left out: they list every tool, so they
# match almost any question and push the specific page down (seen in apex rag eval).
PAGES = [
    "Sketcher_NewSketch", "Sketcher_LeaveSketch", "Sketcher_CreateRectangle",
    "Sketcher_CreateCircle", "Sketcher_CreateLine", "Sketcher_CreatePolyline", "Sketcher_ToggleConstruction",
    "Sketcher_Dimension", "Sketcher_ConstrainCoincidentUnified", "Sketcher_ConstrainPointOnObject",
    "Sketcher_ConstrainHorizontal", "Sketcher_ConstrainVertical", "Sketcher_ConstrainDistanceX",
    "Sketcher_ConstrainDistanceY", "Sketcher_ConstrainDistance", "Sketcher_ConstrainRadius",
    "Sketcher_ConstrainDiameter", "Sketcher_ConstrainEqual", "Sketcher_ConstrainSymmetric",
    "Sketcher_ConstrainLock", "Sketcher_ConstrainBlock", "Sketcher_ConstrainParallel",
    "Sketcher_ConstrainPerpendicular", "Sketcher_ConstrainTangent", "Sketcher_External",
    "PartDesign_Body", "PartDesign_Pad", "PartDesign_Pocket", "PartDesign_Hole",
    "PartDesign_Fillet", "PartDesign_Chamfer", "Part_Box", "Part_Cylinder", "Expressions",
    "Std_ViewFitAll", "Std_Undo",
]

KEEP_INLINE = {"button", "menucommand", "key", "value", "propertydata", "propertyview", "incode",
               "fileName".lower(), "emphasis", "spaces"}
DROP_SECTIONS = ("scripting", "notes for developers", "limitations of the python", "related")


def fetch(page: str, timeout: float = 30.0) -> str:
    query = urllib.parse.urlencode({"action": "parse", "page": page, "prop": "wikitext",
                                    "format": "json", "redirects": 1})
    req = urllib.request.Request(API + "?" + query, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read())
    if "error" in data:
        raise ValueError(data["error"].get("info", "wiki error"))
    return data["parse"]["wikitext"]["*"]


def _gui_command(body: str) -> str:
    fields = {}
    for part in body.split("|")[1:]:
        if "=" in part:
            k, v = part.split("=", 1)
            fields[k.strip().lower()] = v.strip()
    bits = []
    if fields.get("menulocation"):
        bits.append("Menu: " + fields["menulocation"])
    if fields.get("workbenches"):
        bits.append("Workbench: " + fields["workbenches"])
    if fields.get("shortcut"):
        bits.append("Shortcut: " + fields["shortcut"])
    return "\n\n" + "; ".join(bits) + "\n\n" if bits else ""


def _template(m) -> str:
    body = m.group(1)
    name = body.split("|", 1)[0].strip().lower()
    args = body.split("|")[1:]
    if name == "guicommand":
        return _gui_command(body)
    if name == "version":
        return "(FreeCAD %s and later)" % args[0].strip() if args else ""
    if name in KEEP_INLINE:
        return args[-1].strip() if args else ""
    return ""


def wikitext_to_markdown(text: str) -> str:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    text = re.sub(r"</?(translate|languages|noinclude|includeonly)[^>]*>", "", text)
    text = re.sub(r"<syntaxhighlight.*?</syntaxhighlight>", "", text, flags=re.DOTALL)
    text = re.sub(r"<(br|/?span|/?div|/?small|/?code)[^>]*>", " ", text)
    text = re.sub(r"\[\[(?:Image|File):[^\]]*\]\]", "", text)
    text = re.sub(r"\[\[[^\]|]*\|([^\]]*)\]\]", r"\1", text)
    text = re.sub(r"\[\[([^\]]*)\]\]", lambda m: m.group(1).replace("_", " "), text)
    text = re.sub(r"\[https?://\S+ ([^\]]*)\]", r"\1", text)
    for _ in range(6):   # innermost templates first
        text, n = re.subn(r"\{\{([^{}]*)\}\}", _template, text)
        if not n:
            break
    text = re.sub(r"\{\|.*?\|\}", "", text, flags=re.DOTALL)        # tables
    text = text.replace("'''", "").replace("''", "")
    out, dropping = [], False
    for line in text.splitlines():
        h = re.match(r"^(=+)\s*(.*?)\s*=+\s*$", line)
        if h:
            level, title = len(h.group(1)), h.group(2).strip()
            if level <= 2:
                dropping = title.lower().startswith(DROP_SECTIONS)
            if dropping:
                continue
            out.append(("## " if level <= 2 else "### ") + title)
            continue
        if dropping:
            continue
        line = re.sub(r"^#\*\s*", "  - ", line)
        line = re.sub(r"^#\s*", "1. ", line)
        line = re.sub(r"^\*\*?\s*", "- ", line)
        out.append(line.rstrip())
    md = "\n".join(out)
    md = re.sub(r"\n{3,}", "\n\n", md)
    md = re.sub(r"[ \t]{2,}", " ", md)
    return md.strip()


def document(page: str, wikitext: str) -> str:
    title = page.replace("_", " ")
    commands = page if re.match(r"^(Sketcher|PartDesign|Part|Std)_", page) else ""
    head = ["---", "title: %s (FreeCAD wiki)" % title, "platform: freecad",
            "source: FreeCAD wiki: %s" % page, "url: %s%s" % (PAGE_URL, page), "licence: %s" % LICENCE]
    if commands:
        head.append("commands: %s" % commands)
    head.append("---")
    return "\n".join(head) + "\n" + wikitext_to_markdown(wikitext) + "\n"


def import_pages(pages: Iterable[str] = PAGES, folder: Optional[Path] = None, delay_s: float = 0.5,
                 fetcher=fetch, log=print) -> Dict[str, List[str]]:
    folder = Path(folder or wiki_dir())
    folder.mkdir(parents=True, exist_ok=True)
    done, failed = [], []
    for page in pages:
        try:
            (folder / (page + ".md")).write_text(document(page, fetcher(page)), encoding="utf-8")
            done.append(page)
            log("imported %s" % page)
        except Exception as exc:   # one bad page must not stop the import
            failed.append(page)
            log("skipped %s: %s" % (page, exc))
        time.sleep(delay_s)
    return {"imported": done, "failed": failed, "folder": [str(folder)]}
