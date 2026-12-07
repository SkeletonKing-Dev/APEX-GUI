"""Build the static evidence site that CI deploys to GitHub Pages.

    python tools/ci/build_site.py --out site --coverage-html htmlcov --coverage-xml coverage.xml \
        --junit junit.xml --report fixtures=fixtures.txt --report intent=intent.txt

Standard library only. Every input is optional: a missing file becomes a "not produced" row, so the
page still builds when a job was skipped.
"""
import argparse
import datetime as dt
import html
import os
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

STYLE = """
body{font:15px/1.5 system-ui,sans-serif;margin:0;background:#f6f7f9;color:#1d2430}
main{max-width:960px;margin:0 auto;padding:32px 20px}
h1{margin:0 0 4px;font-size:28px} h2{margin:32px 0 10px;font-size:19px}
.meta{color:#5b6573;font-size:13px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-top:20px}
.tile{background:#fff;border:1px solid #dde2e8;border-radius:8px;padding:14px}
.tile b{display:block;font-size:24px} .tile span{color:#5b6573;font-size:13px}
.ok b{color:#17803d} .bad b{color:#b42318}
pre{background:#fff;border:1px solid #dde2e8;border-radius:8px;padding:12px;overflow:auto;font-size:12.5px}
table{border-collapse:collapse;width:100%;background:#fff;border:1px solid #dde2e8}
td,th{padding:6px 10px;border-bottom:1px solid #eef1f4;text-align:left;font-size:14px}
.shots{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px}
.shots figure{margin:0;background:#fff;border:1px solid #dde2e8;border-radius:8px;padding:8px}
.shots img{width:100%;border-radius:4px} figcaption{font-size:13px;color:#5b6573}
a{color:#1f5fbf}
"""


def coverage_percent(path):
    if not path or not os.path.exists(path):
        return None
    return 100.0 * float(ET.parse(path).getroot().get("line-rate", 0))


def junit_counts(path):
    if not path or not os.path.exists(path):
        return None
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root)
    total = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0, "time": 0.0}
    for s in suites:
        for key in ("tests", "failures", "errors", "skipped"):
            total[key] += int(s.get(key, 0))
        total["time"] += float(s.get("time", 0))
    return total


def tile(value, label, ok=None):
    cls = "tile" + ("" if ok is None else (" ok" if ok else " bad"))
    return '<div class="%s"><b>%s</b><span>%s</span></div>' % (cls, html.escape(value), html.escape(label))


def build(args):
    out = Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / ".nojekyll").write_text("")

    tiles, sections = [], []
    tests = junit_counts(args.junit)
    if tests:
        failed = tests["failures"] + tests["errors"]
        tiles.append(tile("%d passed" % (tests["tests"] - failed - tests["skipped"]),
                          "unit tests (%d skipped, %.0f s)" % (tests["skipped"], tests["time"]), failed == 0))
    cov = coverage_percent(args.coverage_xml)
    if cov is not None:
        tiles.append(tile("%.0f%%" % cov, "line coverage (apex + cangi)", cov >= 70))
    if args.coverage_html and os.path.isdir(args.coverage_html):
        shutil.copytree(args.coverage_html, out / "coverage")
        sections.append('<h2>Coverage</h2><p><a href="coverage/index.html">Full coverage report</a> '
                        "(per file, with branch coverage).</p>")

    for item in args.report or []:
        name, _, path = item.partition("=")
        text = Path(path).read_text(errors="replace") if path and os.path.exists(path) else "(not produced in this run)"
        if name == "fixtures" and "fixtures pass" in text:
            last = text.strip().splitlines()[-1]
            passed, total = last.split()[0].split("/")
            tiles.append(tile(last.split()[0], "diagnostic fixtures", passed == total))
        sections.append("<h2>%s</h2><pre>%s</pre>" % (html.escape(REPORT_TITLES.get(name, name)), html.escape(text)))

    evidence = sorted((ROOT / "docs" / "evidence").glob("*.txt"))
    if evidence:
        rows = []
        (out / "evidence").mkdir()
        for p in evidence:
            shutil.copy(p, out / "evidence" / p.name)
            rows.append('<tr><td><a href="evidence/%s">%s</a></td><td>%s</td></tr>' % (
                p.name, p.name, html.escape(EVIDENCE_NOTES.get(p.stem, "recorded evidence"))))
        sections.append("<h2>Recorded evidence (committed in docs/evidence)</h2><table>%s</table>" % "".join(rows))

    shots = sorted((ROOT / "docs" / "screenshots").glob("*.png"))
    if shots:
        (out / "screenshots").mkdir()
        figs = []
        for p in shots:
            shutil.copy(p, out / "screenshots" / p.name)
            figs.append('<figure><a href="screenshots/%s"><img src="screenshots/%s" alt="%s"></a>'
                        "<figcaption>%s</figcaption></figure>" % (p.name, p.name, p.stem, p.stem))
        sections.append('<h2>Screenshots</h2><div class="shots">%s</div>' % "".join(figs))

    repo = os.environ.get("GITHUB_REPOSITORY", "")
    sha = os.environ.get("GITHUB_SHA", "")[:7]
    run = os.environ.get("GITHUB_RUN_ID", "")
    links = []
    if repo:
        base = "https://github.com/" + repo
        links = ['<a href="%s">Repository</a>' % base, '<a href="%s/actions">All CI runs</a>' % base]
        if run:
            links.append('<a href="%s/actions/runs/%s">This build (artifacts)</a>' % (base, run))
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    page = ("<!DOCTYPE html><html lang=en><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'><title>APEX GUI build report</title>"
            "<style>%s</style></head><body><main><h1>APEX GUI build report</h1>"
            '<div class="meta">Built from commit %s on %s by GitHub Actions. %s</div>'
            '<div class="tiles">%s</div>%s</main></body></html>') % (
        STYLE, html.escape(sha or "local"), stamp, " · ".join(links), "".join(tiles), "".join(sections))
    (out / "index.html").write_text(page)
    print("site written to %s" % out)


REPORT_TITLES = {"fixtures": "Diagnostic fixtures (this build)",
                 "intent": "Learned-intent training and evaluation (this build, synthetic data)",
                 "rag": "Guide retrieval evaluation (this build, BM25 on the curated corpus)",
                 "tools": "Guide tool retrieval: which tools reach the prompt (this build)",
                 "smoke": "FreeCAD GUI smoke test (this build)",
                 "verify": "Analytic probe vs FreeCAD (this build)"}
EVIDENCE_NOTES = {"gui-smoke": "FreeCAD GUI smoke test transcript",
                  "intent-eval": "learned-intent evaluation report",
                  "rag-eval": "guide retrieval: BM25 vs vector vs hybrid, curated corpus plus FreeCAD wiki",
                  "verify-freecad": "analytic probe cross-checked against FreeCAD"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    ap.add_argument("--coverage-html")
    ap.add_argument("--coverage-xml")
    ap.add_argument("--junit")
    ap.add_argument("--report", action="append", help="name=path of a text report to include")
    build(ap.parse_args())


if __name__ == "__main__":
    main()
