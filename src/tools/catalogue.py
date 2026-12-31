#!/usr/bin/env python3
"""The repository catalogue: one structured file, two surfaces.

data/repos.json holds every repository and every index row. docs/repos.md (for
people reading on GitHub) and the site's repos page (in the site's own design)
are both rendered from it, so no surface parses another surface's formatting.

  python3 src/tools/catalogue.py --check     # render both, report differences
  python3 src/tools/catalogue.py --write     # write docs/repos.md and the site page
"""

import argparse
import html
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "repos.json"
LEDGER = ROOT / "data" / "ledger.json"
SITE = Path(os.environ.get("SITE_PATH") or ROOT / "site")
MD = ROOT / "docs" / "repos.md"
SITE_PAGE = SITE / "docs" / "repos" / "index.html"

TYPE_ORDER = ["Project", "Coursework", "Fork", "Idea", "Profile"]


UNCOUNTED = {"coursework"}


def plural(n, word):
    if word in UNCOUNTED:
        return f"{n} {word}"
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def slug(text):
    s = text.strip().lower()
    s = re.sub(r"[^\w\s-]", "", s)
    return s.replace(" ", "-")


def md_rows(data):
    """Every row of the doc, in reading order, as (section title, row)."""
    out = []
    for s in data["sections"]:
        out += [(s["title"], r) for r in s["rows"]]
        for ch in s.get("children", []):
            out += [(ch["title"], r) for r in ch["rows"]]
    return out


def row_kind(r, section_title=""):
    if isinstance(section_title, dict):
        section_title = section_title.get("title", "")
    if section_title == "Forks":
        return "fork"
    url = r.get("url") or ""
    if re.search(r"/pull/\d+", url):
        return "pr"
    if re.search(r"/issues/\d+", url):
        return "todo"
    if r.get("badge") == "private organisation":
        return "org"
    return "repo"


def cross_check(data):
    """The two surfaces carry the same repositories, or the run stops.

    The doc and the page show the same repositories in different shapes: the doc
    groups them by plate and leaves the forks out, the page groups them by
    language. Anything else disagreeing means one surface was edited alone.
    """
    site = {r["name"]: r for r in data["repos"] if r.get("site")}
    doc = {r["name"]: r for t, r in md_rows(data) if row_kind(r, t) in ("repo", "fork")}
    if set(site) != set(doc):
        only_site = sorted(set(site) - set(doc))
        only_doc = sorted(set(doc) - set(site))
        raise SystemExit(f"the doc and the page disagree on the repositories: "
                         f"on the page only {only_site}, in the doc only {only_doc}")
    for name, r in doc.items():
        if bool(r.get("private")) != bool(site[name].get("private")):
            raise SystemExit(f"{name}: private on one surface only")
    return len(site)

def count_phrase(rows):
    counts = {}
    for r in rows:
        counts[r["type"]] = counts.get(r["type"], 0) + 1
    return " & ".join(plural(counts[t], t.lower()) for t in TYPE_ORDER if counts.get(t))


def own_rows(section):
    """A section's rows: its own, plus its children's when it only groups them."""
    if section.get("children"):
        rows = list(section["rows"])
        for ch in section["children"]:
            rows += ch["rows"]
        return rows
    return section["rows"]


def heading_of(section):
    return f"{section['title']} ({count_phrase(own_rows(section))})"


def all_rows(data):
    for s in data["sections"]:
        for r in s["rows"]:
            yield s, r
        for ch in s.get("children", []):
            for r in ch["rows"]:
                yield ch, r


def compute_counts(data):
    rows = [r for _s, r in all_rows(data)]
    kinds = [row_kind(r, t) for t, r in all_rows(data)]
    # A private repository has no link, so a row is classified by what it is,
    # never by whether it carries a url.
    pr = [r for r, k in zip(rows, kinds) if k == "pr"]
    todos = [r for r, k in zip(rows, kinds) if k == "todo"]
    org = [r for r in rows if r.get("badge") == "private organisation"]
    repos = [r for r, k in zip(rows, kinds) if k in ("repo", "fork")]
    by_type = {}
    for r in rows:
        by_type[r["type"]] = by_type.get(r["type"], 0) + 1
    merged_section = next((b for s in data["sections"] for b in [s] + s.get("children", [])
                           if b["title"].lower().startswith("open-source contributions, merged")), None)
    merged = len(merged_section["rows"]) if merged_section else 0
    # the hero figure counts every Project row that is not a merged pull request,
    # the one organisation row included, exactly as the index states it
    repo_project = by_type.get("Project", 0) - merged if merged_section else by_type.get("Project", 0)
    ledger = {}
    if LEDGER.exists():
        try:
            ledger = json.loads(LEDGER.read_text(encoding="utf-8"))["problems"]
        except Exception:
            ledger = {}
    facts = data.get("facts", {})
    c = {
        "repositories": len(repos),
        "public": sum(1 for r in repos if not r.get("private")),
        "private": sum(1 for r in repos if r.get("private")),
        "rows": len(rows),
        "pr": len(pr),
        "todos": len(todos),
        "project": by_type.get("Project", 0),
        "coursework": by_type.get("Coursework", 0),
        "fork": by_type.get("Fork", 0),
        "idea": by_type.get("Idea", 0),
        "profile": by_type.get("Profile", 0),
        "repo_project_rows": repo_project,
        "merged": merged,
        "projects_hero": repo_project + merged,
        "problems": ledger.get("total", facts.get("problems", 0)),
        "leetcode": ledger.get("leetcode", facts.get("leetcode", 0)),
        "hackerrank": ledger.get("hackerrank", facts.get("hackerrank", 0)),
        "deepml": ledger.get("deepml", facts.get("deepml", 0)),
        "certificates": facts.get("certificates", 0),
        "students": facts.get("students", 0),
        "years": facts.get("years", "2+"),
    }
    # The site's figures are counted from its own rows, never typed: a typed
    # figure drifts the moment a repository is added, renamed or made private.
    site_rows = [r for r in data["repos"] if r.get("site")]
    public_rows = [r for r in site_rows if not r.get("private")]
    fork_rows = [r for r in public_rows if r.get("fork")]
    doc = [r for _t, r in md_rows(data)]
    kinds = [row_kind(r, t) for t, r in md_rows(data)]
    repo_rows = [r for r, k in zip(doc, kinds) if k in ("repo", "fork")]
    c["repo_total"] = len(repo_rows)
    c["repo_public"] = sum(1 for r in repo_rows if not r.get("private"))
    c["repo_private"] = sum(1 for r in repo_rows if r.get("private"))
    c["rows_total"] = len(doc)
    c["pr_total"] = kinds.count("pr")
    c["todos_total"] = kinds.count("todo")
    c["md_fork_rows"] = kinds.count("fork")
    c["fork_total"] = len(fork_rows)
    c["counts_line"] = (f'{c["repo_total"]} repositories: {c["repo_public"]} public '
                        f'({c["repo_public"] - c["fork_total"]} of them not forks, {c["fork_total"]} forks) '
                        f'and {c["repo_private"]} private')
    c["site_total"] = len(public_rows)
    c["site_public"] = len(public_rows) - len(fork_rows)
    c["site_forks"] = len(fork_rows)
    c["site_private"] = len(site_rows) - len(public_rows)
    return c


def render_md(data, c):
    out = ["# Repositories", ""]
    for para in data["preamble"]:
        out += [para.format(**c), ""]

    out += ["## Contents", ""]
    for s in data["sections"]:
        out.append(f"- [{s['title']} · {len(own_rows(s))}](#{slug(heading_of(s))})")
        for ch in s.get("children", []):
            out.append(f"  - [{ch['title']} · {len(ch['rows'])}](#{slug(heading_of(ch))})")
    out.append("")

    def table(rows):
        out.append("| Repo | Type | Description |")
        out.append("| --- | --- | --- |")
        for r in rows:
            # a private repository has no public page to link to
            name = f"**[{r['name']}]({r['url']})**" if r.get("url") else f"**{r['name']}**"
            if r.get("private"):
                name += " `private`"
            if r.get("badge"):
                name += f" `{r['badge']}`"
            out.append(f"| {name} | {r['type']} | {r['description']} |")

    def block(sec, hashes):
        out.append(f"{hashes} {heading_of(sec)}")
        out.append("")
        if sec.get("notes"):
            out.append(sec["notes"].format(**c))
            out.append("")
        if sec["rows"]:
            table(sec["rows"])

    def blank():
        if out and out[-1] != "":
            out.append("")

    for s in data["sections"]:
        if s.get("blank_before"):
            blank()
        block(s, "##")
        for ch in s.get("children", []):
            if ch.get("blank_before"):
                blank()
            block(ch, "###")
    blank()
    out += ["---", "", data["footer"]]
    return "\n".join(out) + "\n"


def esc(text):
    s = html.escape(text, quote=False)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", s)


def render_site(data, c):
    rows = [r for r in data["repos"] if r.get("site")]
    rows.sort(key=lambda r: r["site"]["order"])
    groups = {}
    for r in rows:
        groups.setdefault(r["site"]["group"], []).append(r)

    lede = (f'<p class="lede"><b>{c["repo_total"]}</b> repositories: <b>{c["repo_public"]}</b> public '
            f'(<b>{c["repo_public"] - c["fork_total"]}</b> of them not forks, <b>{c["fork_total"]}</b> forks) '
            f'and <b>{c["repo_private"]}</b> private. '
            'The private ones are client work, so the name is here and the code is not.</p>')

    body = []
    for group in data["site_groups"]:
        items = groups.get(group, [])
        body.append('        <section class="rgroup">')
        body.append(f'          <h2 class="rgroup__name">{group} <span class="rgroup__n">{len(items)}</span></h2>')
        body.append('          <ul class="rlist">')
        for n, r in enumerate(items):
            if r.get("private"):
                head = f'<span class="rrow__name">{r["name"]}</span> <span class="badge">private</span>'
            else:
                head = (f'<a class="rrow__name" href="{r["url"]}" target="_blank" rel="noopener">'
                        f'{r["name"]}</a>')
            if r.get("fork"):
                head += ' <span class="badge">fork</span>'
            desc = esc(r.get("site_description") or r["description"])
            body.append(f'            <li class="rrow"><div class="rrow__main"><p class="rrow__head">{head}</p>'
                        f'<p class="rrow__desc">{desc}</p></div>'
                        f'<span class="rrow__meta">{r["site"]["meta"]}</span></li>')
        body.append('          </ul>')
        body.append('        </section>')
    return data["site_template"].replace("{lede}", lede).replace("{groups}", "\n".join(body))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    data = json.loads(DATA.read_text(encoding="utf-8"))
    cross_check(data)
    c = compute_counts(data)
    md = render_md(data, c)
    site = render_site(data, c)
    print(json.dumps({k: c[k] for k in ("repositories", "public", "private", "rows", "pr", "todos",
                                        "project", "coursework", "fork", "idea", "profile",
                                        "projects_hero", "problems", "repo_total", "repo_public",
                                        "repo_private", "fork_total", "rows_total", "site_total",
                                        "site_public", "site_private", "site_forks")}, ensure_ascii=False))
    if args.check:
        cur_md = MD.read_text(encoding="utf-8") if MD.exists() else ""
        cur_site = SITE_PAGE.read_text(encoding="utf-8") if SITE_PAGE.exists() else ""
        print("docs/repos.md:", "identical" if md == cur_md else "DIFFERS")
        print("site page:", "identical" if site == cur_site else "DIFFERS")
        if md != cur_md:
            Path("/tmp/md.new").write_text(md, encoding="utf-8")
        if site != cur_site:
            Path("/tmp/site.new").write_text(site, encoding="utf-8")
    if args.write:
        MD.write_text(md, encoding="utf-8")
        SITE_PAGE.write_text(site, encoding="utf-8")
        print("written")


if __name__ == "__main__":
    main()
