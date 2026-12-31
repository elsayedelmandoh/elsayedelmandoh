"""builds dark_mode.svg + light_mode.svg for the github profile readme.
needs env ACCESS_TOKEN (classic PAT: repo + read:user). no token = offline preview with dummy numbers.
"""
import json
import os
from datetime import date, datetime
from html import escape
from pathlib import Path

import re

import requests
from concurrent.futures import ThreadPoolExecutor


# ---------- config: edit these ----------
USER = "elsayedelmandoh"
BIRTHDAY = date(2002, 6, 18)
X_HANDLE = "aangparker"              # TODO: confirm (old readme had aangpy)
EMAIL = "elsayedelmandoh7@gmail.com"
LINKEDIN = "elsayed-elmandoh-b5849a1b8"
W = 60                               # char width of the right column
# ----------------------------------------

ROOT = Path(__file__).resolve().parent.parent          # the repository root
API = "https://api.github.com/graphql"


def load_env(path):
    """Load KEY=VALUE lines into os.environ; real env vars win."""
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


load_env(ROOT / ".env")
TOKEN = os.environ.get("ACCESS_TOKEN")


import time


def _req(method, url, **kw):
    """request with retries on transient github/network failures."""
    last = None
    for attempt in range(6):
        try:
            r = requests.request(method, url, timeout=60, **kw)
            if r.status_code in (429, 500, 502, 503, 504):
                last = f"HTTP {r.status_code}"
                time.sleep(2 * (attempt + 1))
                continue
            r.raise_for_status()
            return r
        except (requests.ConnectionError, requests.Timeout) as exc:
            last = str(exc)
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"giving up on {url}: {last}")


def gql(query, variables):
    r = _req("POST", API, json={"query": query, "variables": variables},
             headers={"Authorization": f"bearer {TOKEN}"})
    data = r.json()
    if "errors" in data:
        raise RuntimeError(data["errors"])
    return data["data"]


OTHER_COLOR = "#8b949e"
TOP_LANGS = 6


def fetch_langs():
    """bytes per language over my non-fork repos -> [(name, color, bytes)] top 6 + other."""
    totals, cursor = {}, None
    while True:
        d = gql("""query($l:String!,$c:String){user(login:$l){repositories(first:100,after:$c,
            ownerAffiliations:OWNER,isFork:false){pageInfo{hasNextPage endCursor}
            nodes{languages(first:10,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}}}}""",
                {"l": USER, "c": cursor})["user"]["repositories"]
        for repo in d["nodes"]:
            for e in repo["languages"]["edges"]:
                name = e["node"]["name"]
                color, size = totals.get(name, (e["node"]["color"], 0))
                totals[name] = (color, size + e["size"])
        if not d["pageInfo"]["hasNextPage"]:
            break
        cursor = d["pageInfo"]["endCursor"]
    return rank_langs([(n, c, b) for n, (c, b) in totals.items()])


EXCLUDE_LANGS = {"Jupyter Notebook"}  # notebook json bytes swamp real code
MIN_SHARE = 0.01  # langs under 1% fold into "other"


def rank_langs(items):
    items = sorted((x for x in items if x[0] not in EXCLUDE_LANGS), key=lambda x: -x[2])
    total = sum(b for _, _, b in items) or 1
    keep = [x for x in items if x[2] / total >= MIN_SHARE][:TOP_LANGS]
    rest = sum(b for _, _, b in items) - sum(b for _, _, b in keep)
    return keep + ([("Other", OTHER_COLOR, rest)] if rest else [])


def list_branches(owner, name):
    """every branch name in one repo (rest, 100 per page)."""
    out, page = [], 1
    while True:
        r = _req("GET", f"https://api.github.com/repos/{owner}/{name}/branches",
                 params={"per_page": 100, "page": page},
                 headers={"Authorization": f"bearer {TOKEN}"})
        page_items = r.json()
        out += [b["name"] for b in page_items]
        if len(page_items) < 100:
            return out
        page += 1


def branch_authored(owner, name, branch, uid):
    """{oid: parent count} for the commits he authored reachable from one branch."""
    seen = {}
    if True:
        cursor = None
        while True:
            h = gql("""query($o:String!,$n:String!,$q:String!,$uid:ID!,$c:String){
                repository(owner:$o,name:$n){ref(qualifiedName:$q){target{... on Commit{
                history(first:100,after:$c,author:{id:$uid}){
                pageInfo{hasNextPage endCursor} nodes{oid parents(first:2){totalCount}}}}}}}}""",
                    {"o": owner, "n": name, "q": f"refs/heads/{branch}", "uid": uid, "c": cursor}
                    )["repository"]["ref"]
            if not h or not h["target"]:
                break
            h = h["target"]["history"]
            for n in h["nodes"]:
                seen[n["oid"]] = n["parents"]["totalCount"]
            if not h["pageInfo"]["hasNextPage"]:
                break
            cursor = h["pageInfo"]["endCursor"]
    return seen


BRANCH_CACHE = ROOT / ".branchwalk.json"


def all_authored_commits(owned, uid):
    """{oid: parent count} for every commit he authored on any branch of any repo he owns.

    branches are listed first (rest, parallel per repo) then walked in parallel per
    branch, because one repo can hold over a hundred branches and walking them one
    repo at a time makes that repo the whole build time.
    """
    key = sorted((r["owner"]["login"], r["name"]) for r in owned)
    if BRANCH_CACHE.exists():
        c = json.loads(BRANCH_CACHE.read_text(encoding="utf-8"))
        if c.get("key") == key and c.get("uid") == uid and "per_repo" in c:
            print("branch walk: cache hit,", len(c["authored"]), "commits")
            return c["authored"], c["per_repo"]
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=16) as pool:
        lists = list(pool.map(
            lambda r: (r["owner"]["login"], r["name"],
                       list_branches(r["owner"]["login"], r["name"])), owned))
    pairs = [(o, n, b) for o, n, bs in lists for b in bs]
    print("branch walk: %d branches in %d repos, listed in %.1fs"
          % (len(pairs), len(lists), time.time() - t0))
    with ThreadPoolExecutor(max_workers=32) as pool:
        maps = list(pool.map(lambda p: branch_authored(p[0], p[1], p[2], uid), pairs))
    authored, by_repo = {}, {}
    for (o, n, _b), m in zip(pairs, maps):
        authored.update(m)
        by_repo.setdefault(n, set()).update(m)
    per_repo = {n: len(oids) for n, oids in by_repo.items()}
    print("branch walk: %d authored commits in %.1fs" % (len(authored), time.time() - t0))
    BRANCH_CACHE.write_text(json.dumps({"key": key, "uid": uid, "authored": authored,
                                        "per_repo": per_repo}), encoding="utf-8")
    return authored, per_repo


def fetch_contributions():
    """(all-time total, every day) by summing one span per contribution year.

    contributionsCollection defaults to a rolling year, so each year of
    contributionYears is queried in its own span inside that calendar year and the
    calendars are joined; the current year stops today.
    """
    years = gql("""query($l:String!){user(login:$l){contributionsCollection{contributionYears}}}""",
                {"l": USER})["user"]["contributionsCollection"]["contributionYears"]
    today = date.today()
    total, days = 0, []
    for year in sorted(years):
        frm = f"{year}-01-01T00:00:00Z"
        to = (f"{today.isoformat()}T23:59:59Z" if year == today.year
              else f"{year}-12-31T23:59:59Z")
        cal = gql("""query($l:String!,$f:DateTime!,$t:DateTime!){user(login:$l){
            contributionsCollection(from:$f,to:$t){contributionCalendar{totalContributions
            weeks{contributionDays{date contributionCount contributionLevel}}}}}}""",
                  {"l": USER, "f": frm, "t": to}
                  )["user"]["contributionsCollection"]["contributionCalendar"]
        total += cal["totalContributions"]
        days += [dict(date=d["date"], count=d["contributionCount"], level=d["contributionLevel"])
                 for w in cal["weeks"] for d in w["contributionDays"]]
    print("contributions: %d years, %d total, %d days" % (len(years), total, len(days)))
    return total, days


def fetch_stats():
    if not TOKEN:
        print("no ACCESS_TOKEN -> offline preview with dummy numbers")
        return dict(repos=0, contributed=0, stars=0, commits=0, followers=0, add=0, dele=0,
                    contrib_total=0, contrib_last_year=0, calendar=[], all_days=[], langs=[])

    u = gql("""query($l:String!){user(login:$l){id createdAt
        followers{totalCount}
        repositories(ownerAffiliations:OWNER){totalCount}
        repositoriesContributedTo(contributionTypes:[COMMIT,PULL_REQUEST,REPOSITORY]){totalCount}}}""",
            {"l": USER})["user"]
    uid = u["id"]

    # all repos i can commit to (owner / collaborator / org)
    repos, cursor = [], None
    while True:
        d = gql("""query($l:String!,$c:String){user(login:$l){repositories(first:100,after:$c,
            ownerAffiliations:[OWNER,COLLABORATOR,ORGANIZATION_MEMBER]){
            pageInfo{hasNextPage endCursor}
            nodes{name stargazerCount owner{login} defaultBranchRef{name}}}}}""",
                {"l": USER, "c": cursor})["user"]["repositories"]
        repos += d["nodes"]
        if not d["pageInfo"]["hasNextPage"]:
            break
        cursor = d["pageInfo"]["endCursor"]

    stars = sum(r["stargazerCount"] for r in repos if r["owner"]["login"] == USER)

    # commits he authored on each repo's default branch, and the lines of code
    # those commits added and removed. counted per repo, not from the opaque
    # contributionsCollection field, so the number does not depend on the token.
    add = dele = 0
    default_oids = set()
    for r in repos:
        if not r["defaultBranchRef"]:
            continue
        cursor = None
        while True:
            h = gql("""query($o:String!,$n:String!,$uid:ID!,$c:String){repository(owner:$o,name:$n){
                defaultBranchRef{target{... on Commit{history(first:100,after:$c,author:{id:$uid}){
                totalCount pageInfo{hasNextPage endCursor} nodes{oid additions deletions}}}}}}}""",
                    {"o": r["owner"]["login"], "n": r["name"], "uid": uid, "c": cursor}
                    )["repository"]["defaultBranchRef"]["target"]["history"]
            for n in h["nodes"]:
                add += n["additions"]
                dele += n["deletions"]
                if r["owner"]["login"] == USER:
                    default_oids.add(n["oid"])
            if not h["pageInfo"]["hasNextPage"]:
                break
            cursor = h["pageInfo"]["endCursor"]

    # every commit he authored, on every branch of every repo he owns
    owned = [r for r in repos if r["owner"]["login"] == USER]
    authored, per_repo = all_authored_commits(owned, uid)
    commits = len(authored)
    merges = sum(1 for parents in authored.values() if parents >= 2)
    non_default = len(set(authored) - default_oids)

    # heatmap grid stays the default last-year window; the numbers are all-time
    cal = gql("""query($l:String!){user(login:$l){contributionsCollection{contributionCalendar{
        totalContributions weeks{contributionDays{date contributionCount contributionLevel}}}}}}""",
              {"l": USER})["user"]["contributionsCollection"]["contributionCalendar"]
    calendar = [[dict(date=d["date"], count=d["contributionCount"], level=d["contributionLevel"])
                 for d in w["contributionDays"]] for w in cal["weeks"]]
    contrib_total, all_days = fetch_contributions()

    langs = fetch_langs()

    return dict(repos=u["repositories"]["totalCount"],
                contributed=u["repositoriesContributedTo"]["totalCount"],
                stars=stars, commits=commits, followers=u["followers"]["totalCount"],
                merges=merges, non_default=non_default, repos_with_commits=sum(1 for c in per_repo.values() if c),
                add=add, dele=dele, contrib_total=contrib_total,
                contrib_last_year=cal["totalContributions"], calendar=calendar,
                all_days=all_days, langs=langs)


def repo_index():
    """Counts from docs/repos.md, the hand-kept index.

    Returns the (N) declared on each heading, the tally of the Type column, and
    the problem total the index states, for example
    {"Projects": 14, "Project": 66, "Course": 32, "Problems solved": 259}.
    """
    path = ROOT / "docs" / "repos.md"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    counts, types, problems = {}, {}, None
    in_contributions = False
    for line in text.splitlines():
        if line.startswith("#"):
            # The contributions block holds pull requests and issues, not
            # repositories: its rows are typed Project or Fork but they are
            # not repositories, so they never count towards the project figure.
            # Its own sub-headings (Merged, Open, Todo) keep the flag set; only
            # the next top-level section clears it.
            # Any heading that is not a contributions heading ends that block,
            # at whatever depth it sits: the Forks subsection lives under
            # Projects and its rows are repositories, not pull requests.
            if "open-source contributions" in line.lower():
                in_contributions = True
            else:
                in_contributions = False
            m = re.match(r"#{2,4}\s+(.+?)\s*\((\d+)[^)]*\)\s*$", line)
            if m:
                counts[m.group(1).strip()] = int(m.group(2))
            continue
        if line.startswith("| **[") and in_contributions:
            continue
        if line.startswith("| **["):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 2:
                types[cells[1]] = types.get(cells[1], 0) + 1
        if problems is None:
            m = re.search(r"(\d[\d,]*)\s+solutions across", line)
            if m:
                problems = int(m.group(1).replace(",", ""))
    counts.update(types)
    if problems is not None:
        counts["Problems solved"] = problems
    return counts


HERO_URL = ("https://raw.githubusercontent.com/elsayedelmandoh/"
            "elsayedelmandoh.github.io/main/docs/index.html")

LEDGER_URL = ("https://raw.githubusercontent.com/elsayedelmandoh/"
              "elsayedelmandoh/main/data/ledger.json")

# The profile job runs the ledger fetch itself and hands this script the file it
# just wrote, so the card is drawn from the same read as the site hero. Without
# it, the published ledger is read instead.
LEDGER_PATH = os.environ.get("LEDGER_PATH")


def problems_solved(fallback=None):
    """The problems-solved figure the ledger carries, so the card cannot drift from it.

    One read of the three platforms feeds the site and this card. When the job
    passes LEDGER_PATH, that file is the ledger for this run; otherwise the
    published ledger is read, and the hero strip is the last resort.
    """
    if LEDGER_PATH:
        try:
            led = json.loads(Path(LEDGER_PATH).read_text(encoding="utf-8"))
            total = (led.get("problems") or {}).get("total")
            if total:
                return int(total)
        except Exception:
            pass
    try:
        led = _req("GET", LEDGER_URL).json()
        total = (led.get("problems") or {}).get("total")
        if total:
            return int(total)
    except Exception:
        pass
    try:
        html = _req("GET", HERO_URL).text
    except Exception:
        return fallback
    m = re.search(r'data-count="(\d+)">\d+</span></span>\s*'
                  r'<span class="ledger__l">Problems solved', html)
    return int(m.group(1)) if m else fallback


def uptime():
    t = date.today()
    y, m, d = t.year - BIRTHDAY.year, t.month - BIRTHDAY.month, t.day - BIRTHDAY.day
    if d < 0:
        m -= 1
        prev_month_days = (date(t.year, t.month, 1) - date.resolution).day
        d += prev_month_days
    if m < 0:
        y -= 1
        m += 12
    return f"{y} years, {m} months, {d} days"


# ---------- svg rendering ----------
# the generated cards carry the same tokens as src/tools/build_readme_blocks.py, so
# they sit inside the designed GitHub section instead of looking like github's
# defaults: page #0E0D0A, card #15130E, green #00FF00, 10% ink hairlines,
# Fraunces for the numbers and IBM Plex Mono for the labels.
DARK = dict(page="#0E0D0A", card="#15130E", stroke="rgba(244,239,228,0.12)",
            ink="#F4EFE4", muted="#9A9282", body="#CFC7B6", gold="#00FF00",
            hair="rgba(244,239,228,0.10)")
LIGHT = dict(page="#F7F2E6", card="#FCF9F1", stroke="rgba(22,33,31,0.16)",
             ink="#16211F", muted="#6C7A75", body="#3B4A46", gold="#0A6B0A",
             hair="rgba(22,33,31,0.12)")
THEMES = {"dark_mode": DARK, "light_mode": LIGHT}

# one green ramp for the contribution grid, empty cell first: near-background
# at the empty end, #00FF00 at the top step, four steps spaced by luminance
HEAT = {"dark_mode": ["#131A10", "#004200", "#006C00", "#009B00", "#00FF00"],
        "light_mode": ["#EDF3E8", "#C6E3B8", "#93CB80", "#4E9F38", "#0A6B0A"]}
# steps of the same green for the language bars, biggest share first; the last entry is "Other"
LANGS_RAMP = {"dark_mode": ["#00FF00", "#00D000", "#00A200", "#007800", "#005600", "#004000", "#9A9282"],
              "light_mode": ["#0A6B0A", "#22861A", "#3FA32E", "#63B857", "#8CCB82", "#B8DDB0", "#6C7A75"]}
RAMP_N = 7

esc = escape


def kv(key, segs):
    if isinstance(segs, str):
        segs = [(segs, "val")]
    vlen = sum(len(t) for t, _ in segs)
    pad = max(2, W - 5 - len(key) - vlen)
    val = "".join(f'<tspan class="{c}">{esc(t)}</tspan>' for t, c in segs)
    return (f'<tspan class="cc">. </tspan><tspan class="key">{esc(key)}</tspan>:'
            f'<tspan class="cc"> {"." * pad} </tspan>{val}')


def rule(title):
    return f'{esc(title)} <tspan class="cc">{"-" * (W - len(title) - 1)}</tspan>'


HERO = ROOT / "assets" / "readme-hero-dark.svg"
FACE_RE = re.compile(r"@font-face\{[^}]+\}")
FACES_NUM = {("Fraunces", 600), ("IBM Plex Mono", 500)}
FACES_MONO = {("IBM Plex Mono", 500), ("IBM Plex Mono", 700)}


def face_css(wanted):
    """the @font-face rules already embedded in the designed hero block.

    github strips external fonts from svg, so the type has to travel with the
    file; lifting the rules keeps every asset on the same faces as the blocks.
    """
    try:
        hero = HERO.read_text(encoding="utf-8")
    except OSError:
        return ""
    keep = []
    for rule in FACE_RE.findall(hero):
        fam = re.search(r"font-family:'([^']+)'", rule)
        wt = re.search(r"font-weight:(\d+)", rule)
        if fam and wt and (fam.group(1), int(wt.group(1))) in wanted:
            keep.append(rule)
    return "\n".join(keep)


def decl(pal, theme=None):
    """css custom properties for one palette (plus the bar ramp for that theme)."""
    v = dict(page=pal["page"], card=pal["card"], stroke=pal["stroke"], ink=pal["ink"],
             mu=pal["muted"], bd=pal["body"], gold=pal["gold"], hair=pal["hair"])
    if theme:
        for i, c in enumerate(LANGS_RAMP[theme]):
            v[f"l{i}"] = c
    return "".join(f"--{k}:{x};" for k, x in v.items())


def style(pal=None, wanted=FACES_NUM):
    """light by default and dark through prefers-color-scheme, like the blocks."""
    if pal is None:
        v = (f":root{{{decl(LIGHT, 'light_mode')}}}"
             f"@media (prefers-color-scheme: dark){{:root{{{decl(DARK, 'dark_mode')}}}}}")
    else:
        v = f":root{{{decl(pal)}}}"
    ramp = "".join(f".l{i}{{fill:var(--l{i})}}" for i in range(RAMP_N))
    return f"""{face_css(wanted)}
{v}
text{{font-family:'IBM Plex Sans',-apple-system,'Segoe UI',Helvetica,Arial,sans-serif}}
.m{{font-family:'IBM Plex Mono',ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-weight:500}}
.n{{font-family:'Fraunces',Georgia,'Times New Roman',serif;font-weight:600}}
.frame{{fill:var(--page);stroke:var(--stroke)}}
.card{{fill:var(--card);stroke:var(--stroke)}}
.hair{{stroke:var(--hair)}}
.gold{{fill:var(--gold)}}.tx{{fill:var(--ink)}}.mu{{fill:var(--mu)}}.bd{{fill:var(--bd)}}
{ramp}"""


def est(t, size, kind):
    """advance-width estimate; the action installs nothing but requests, so no PIL."""
    return size * len(t) * {"m": 0.62, "n": 0.62, "s": 0.52}[kind]


class Panel:
    """one generated card: page frame, inner cards, measured text."""

    def __init__(self, w, h, label, pal=None, wanted=FACES_NUM, rx=22):
        self.w, self.h, self.label = w, h, label
        self.style = style(pal, wanted)
        self.parts = [f'<rect x="0.5" y="0.5" width="{w - 1:.1f}" height="{h - 1:.1f}" '
                      f'rx="{rx}" class="frame"/>']

    def add(self, xml):
        self.parts.append(xml)

    def card(self, x, y, w, h, accent=False):
        s = ' stroke="var(--gold)" stroke-width="1.5"' if accent else ""
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                 f'rx="14" class="card"{s}/>')

    def hair(self, x1, x2, y):
        self.add(f'<line x1="{x1:.1f}" y1="{y:.1f}" x2="{x2:.1f}" y2="{y:.1f}" class="hair"/>')

    def text(self, x, y, t, size=14, cls="bd", kind="s", anchor="start", ls=None):
        wd = est(t, size, kind)
        lo = {"start": x, "middle": x - wd / 2, "end": x - wd}[anchor]
        assert lo >= 0 and lo + wd <= self.w, \
            f"text overflows {self.w}px: {t!r} ({lo:.0f}..{lo + wd:.0f})"
        a = "" if anchor == "start" else f' text-anchor="{anchor}"'
        l = f' letter-spacing="{ls}"' if ls else ""
        k = {"s": "", "m": " m", "n": " n"}[kind]
        self.add(f'<text x="{x:g}" y="{y:g}" font-size="{size}" class="{cls}{k}"{l}{a}>'
                 f"{esc(t)}</text>")
        return wd

    def render(self):
        return ("<?xml version='1.0' encoding='UTF-8'?>\n"
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}" role="img" '
                f'aria-label="{esc(self.label, quote=True)}">\n'
                f"<title>{esc(self.label)}</title>\n<style>\n{self.style}\n</style>\n"
                + "\n".join(self.parts) + "\n</svg>\n")


def tile(p, x, y, w, h, label, value, sub=None, size=34, accent=False):
    """one inner card: mono eyebrow, hairline, Fraunces number, mono footnote.

    sub is a string, or (text, css class) pairs so a figure inside it can read
    in the ink colour while the words around it stay muted.
    """
    p.card(x, y, w, h, accent)
    p.text(x + 16, y + 27, label.upper(), 9.5, "mu", "m", ls=1.5)
    p.hair(x + 16, x + w - 16, y + 38)
    p.text(x + 16, y + 38 + size * 0.78, value, size, "gold", "n")
    if isinstance(sub, str):
        sub = [(sub, "mu")]
    if sub:
        spans = "".join(f'<tspan class="{c}">{esc(t)}</tspan>' for t, c in sub)
        p.add(f'<text x="{x + 16:g}" y="{y + h - 13}" font-size="9.5" class="m">{spans}</text>')


def build(theme, s):
    """the terminal card, dark_mode.svg and light_mode.svg."""
    n = lambda x: f"{x:,}"
    rows = [
        rule(f"{USER}@elmandoh"),
        kv("Role", "NLP / LLM Engineer"),
        kv("Uptime", uptime()),
        kv("Host", "Queen's University, Kingston ON"),
        kv("Kernel", "LLMs, RAG, Agentic AI"),
        "",
        kv("Languages.Programming", "Python, SQL"),
        kv("Frameworks", "PyTorch, TensorFlow, LangGraph, FastAPI"),
        kv("AI.LLM", "Gemini, Groq, Ollama, QLoRA, Hugging Face"),
        kv("AI.RAG", "LangChain, ChromaDB, Streamlit, Gradio"),
        kv("AI.CV/RL", "YOLOv8, OpenCV, Stable-Baselines3"),
        kv("Infra", "Docker, AWS, Linux"),
        kv("Languages.Real", "Arabic, English, Russian"),
        "",
        kv("Hobbies.Mind", "Chess, 5GW/6GW warfare"),
        kv("Hobbies.Body", "Gym"),
        "",
        rule("- Contact"),
        kv("Email.Personal", EMAIL),
        kv("LinkedIn", LINKEDIN),
        kv("GitHub", USER),
        kv("X", f"@{X_HANDLE}"),
        "",
        rule("- GitHub Stats"),
        kv("Repos", [(n(s["repos"]), "val"), (" {Contributed: ", "text"), (n(s["contributed"]), "val"), ("}", "text")]),
        kv("Stars", n(s["stars"])),
        kv("Commits", n(s["commits"])),
        kv("Contributions", [(n(s["contrib_total"]), "val"), (" (all time)", "text")]),
        kv("Followers", n(s["followers"])),
        kv("Lines of Code", [(n(s["add"] - s["dele"]), "val"), (" ( ", "text"),
                             (f'{n(s["add"])}++', "add"), (", ", "text"),
                             (f'{n(s["dele"])}--', "dele"), (" )", "text")]),
    ]
    ascii_lines = (ROOT / "assets" / "ascii.txt").read_text().splitlines()
    c = THEMES[theme]
    size = min(12, 360 / max(0.62 * max((len(l) for l in ascii_lines), default=1), 1))
    height = max(len(rows) * 20, len(ascii_lines) * size * 1.17) + 50
    right = "".join(f'<tspan x="400" y="{30 + i * 20}">{r}</tspan>' for i, r in enumerate(rows))
    left = "".join(f'<tspan x="15" y="{30 + i * size * 1.17:.1f}">{esc(l)}</tspan>'
                   for i, l in enumerate(ascii_lines))
    return f"""<?xml version='1.0' encoding='UTF-8'?>
<svg xmlns="http://www.w3.org/2000/svg" width="990" height="{height:.0f}" font-size="16px">
<style>
{style(c, FACES_MONO)}
.ascii {{ font-size: {size:.1f}px; fill: {c['body']}; }}
.main  {{ font-size: 16px; }}
.key {{ fill: {c['gold']}; }} .val {{ fill: {c['ink']}; }} .cc {{ fill: {c['muted']}; }}
.add {{ fill: {c['gold']}; }} .dele {{ fill: {c['muted']}; }} .text {{ fill: {c['body']}; }}
</style>
<rect width="990" height="{height:.0f}" fill="{c['page']}" rx="15"/>
<rect x="0.5" y="0.5" width="989" height="{height - 1:.0f}" rx="15" fill="none"
      stroke="{c['stroke']}"/>
<text class="ascii m" xml:space="preserve">{left}</text>
<text class="main m" xml:space="preserve">{right}</text>
</svg>
"""


LEVELS = ["NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"]
CELL, GAP, PAD = 11, 3, 16
STEP = CELL + GAP
LEFT, TOP = 26, 50  # weekday-label gutter, grid top
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MIN_MONTH_GAP = 3  # columns between month labels


def build_heatmap(theme, s):
    c, colors = THEMES[theme], HEAT[theme]
    total = s["contrib_last_year"]  # the grid is one year wide
    weeks = max(len(s["calendar"]), 53)
    gx = PAD + LEFT
    width = gx + weeks * STEP - GAP + PAD
    grid_bottom = TOP + 7 * STEP - GAP
    height = grid_bottom + 41
    p = Panel(width, height, f"{total:,} contributions in the last year",
              pal=c, wanted=FACES_MONO, rx=20)
    count = p.text(PAD, 26, f"{total:,}", 20, "gold", "n")
    p.text(PAD + count + 10, 25, "CONTRIBUTIONS IN THE LAST YEAR", 9, "mu", "m", ls=1.5)
    months, prev_month, last_x, rects = [], None, None, []
    for x, week in enumerate(s["calendar"]):
        if week:
            m = int(week[0]["date"][5:7])
            if m != prev_month and (last_x is None or x - last_x >= MIN_MONTH_GAP):
                months.append(p.text(gx + x * STEP, TOP - 8, MONTHS[m - 1], 9, "mu", "m"))
                last_x = x
            prev_month = m
        for d in week:
            wd = (datetime.strptime(d["date"], "%Y-%m-%d").weekday() + 1) % 7  # Sunday=0
            lvl = LEVELS.index(d["level"]) if d["level"] in LEVELS else 0
            label = f'{d["count"]} contribution{"" if d["count"] == 1 else "s"} on {d["date"]}'
            rects.append(f'<rect x="{gx + x * STEP}" y="{TOP + wd * STEP}" width="{CELL}" '
                         f'height="{CELL}" rx="2.5" fill="{colors[lvl]}">'
                         f"<title>{esc(label)}</title></rect>")
    p.add("".join(rects))
    for r, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        p.text(gx - 8, TOP + r * STEP + 9, name, 9, "mu", "m", anchor="end")
    ly = grid_bottom + 17
    more = p.text(width - PAD, ly + 9, "MORE", 9, "mu", "m", anchor="end")
    lx = width - PAD - more - 10 - (5 * STEP - GAP)  # left edge of the first legend square
    for i, col in enumerate(colors):
        p.add(f'<rect x="{lx + i * STEP:.1f}" y="{ly}" width="{CELL}" height="{CELL}" '
              f'rx="2.5" fill="{col}"/>')
    p.text(lx - 10, ly + 9, "LESS", 9, "mu", "m", anchor="end")
    return p.render()


GEN = ROOT / "assets" / "generated"
HEAT_FILES = {"dark_mode": GEN / "contrib_dark.svg", "light_mode": GEN / "contrib_light.svg"}
TILE_W, TILE_GAP, TILE_X = 216, 16, 28
W3 = (1144 - 2 * TILE_GAP) // 3  # three cards on the same 1144 grid


def build_stats(s):
    n = lambda x: f"{x:,}"
    idx = s.get("index") or {}
    active_days = s.get("active_days")
    if active_days is None:
        active_days = sum(1 for d in s["all_days"] if d["count"] > 0)
    cur, best = s.get("streak") or streak_stats(s["all_days"], date.today().isoformat())
    net, add, dele = s["add"] - s["dele"], f'+{s["add"]:,}', f'-{s["dele"]:,}'
    projects = idx.get("Project", idx.get("Projects", 0))
    problems = problems_solved(idx.get("Problems solved", 0))

    # two rows of five equal cards: how consistently he shows up and how much
    # he ships on the first, what the work has reached and how big it is on the
    # second. one size throughout, so the grid reads as a single sheet.
    p = Panel(1200, 256, "github stats")
    y1, y2, h = 20, 136, 100

    top = [("Total contributions", n(s["contrib_total"]), "All time"),
           ("Commits", n(s["commits"]), None),
           ("Active days", n(active_days), "Days with a contribution"),
           ("Streak", n(cur), [("Best ", "mu"), (n(best), "tx"), (" days", "mu")]),
           ("Problems solved", n(problems), "LeetCode, HackerRank, Deep-ML")]
    for i, (lab, val, sub) in enumerate(top):
        tile(p, TILE_X + i * (TILE_W + TILE_GAP), y1, TILE_W, h, lab, val, sub)

    bottom = [("Repositories", n(s["repos"]),
               [(f'+ {n(s["contributed"])}', "tx"), (" contributed to", "mu")]),
              ("Projects", n(projects), "Listed in the repo index"),
              ("Stars", n(s["stars"]), None),
              ("Followers", n(s["followers"]), None)]
    for i, (lab, val, sub) in enumerate(bottom):
        tile(p, TILE_X + i * (TILE_W + TILE_GAP), y2, TILE_W, h, lab, val, sub)
    lx = TILE_X + 4 * (TILE_W + TILE_GAP)
    tile(p, lx, y2, TILE_W, h, "Lines of code", n(net), None, accent=True)
    x = lx + 16
    for txt, cls in ((add, "gold"), (dele, "mu")):
        wd = est(txt, 11, "m")
        p.add(f'<text x="{x:.1f}" y="{y2 + h - 13}" font-size="11" class="m {cls}">{esc(txt)}</text>')
        x += wd + 12

    p.label = (f"GitHub stats: {n(s['contrib_total'])} contributions all time, "
               f"{n(s['commits'])} commits, {n(active_days)} active days, "
               f"a {n(cur)} day streak with {n(best)} as the best, "
               f"{n(problems)} problems solved across LeetCode, HackerRank and Deep-ML, "
               f"{n(s['repos'])} repositories, {n(projects)} projects, "
               f"{n(s['stars'])} stars, {n(s['followers'])} followers and "
               f"{n(net)} net lines of code ({add} {dele})")
    return p.render()


def streak_stats(days, today=None):
    """(current, longest) from a flat list of days. current may end today or yesterday."""
    if today:
        days = [d for d in days if d["date"] <= today]
    days.sort(key=lambda d: d["date"])
    longest = run = 0
    for d in days:
        run = run + 1 if d["count"] > 0 else 0
        longest = max(longest, run)
    if days and days[-1]["count"] == 0:
        days = days[:-1]  # today still in progress
    current = 0
    for d in reversed(days):
        if d["count"] <= 0:
            break
        current += 1
    return current, longest


def build_langs(s):
    langs = s.get("langs") or []
    total = sum(b for _, _, b in langs)
    if not total:
        p = Panel(1200, 110, "Top languages: no data")
        p.text(28, 30, "TOP LANGUAGES", 9, "gold", "m", ls=1.6)
        p.text(600, 72, "No data", 14, "mu", "m", anchor="middle")
        return p.render()
    rows = (len(langs) + 3) // 4
    p = Panel(1200, 86 + rows * 28, "Top languages: " + ", ".join(
        f"{n} {b * 100 / total:.1f}%" for n, _, b in langs))
    p.text(28, 30, "TOP LANGUAGES", 9, "gold", "m", ls=1.6)
    p.text(28 + est("TOP LANGUAGES", 9, "m") + 9 * 1.6 + 10, 30, "BY BYTES ACROSS MY REPOSITORIES",
           9, "mu", "m", ls=1.5)
    bx, bw, by = 28, 1144, 46
    p.add(f'<rect x="{bx}" y="{by}" width="{bw}" height="12" rx="6" fill="var(--hair)"/>'
          f'<clipPath id="bc"><rect x="{bx}" y="{by}" width="{bw}" height="12" rx="6"/></clipPath>'
          '<g clip-path="url(#bc)">')
    x = bx
    for i, (_, _, b) in enumerate(langs):
        w = bw * b / total
        p.add(f'<rect x="{x:.2f}" y="{by}" width="{w:.2f}" height="12" class="l{i}"/>')
        x += w
    p.add("</g>")
    for i, (name, _, b) in enumerate(langs):
        lx, ly = 28 + (i % 4) * 280, 88 + (i // 4) * 28
        p.add(f'<circle cx="{lx + 5}" cy="{ly - 4}" r="5" class="l{i}"/>')
        p.text(lx + 18, ly, f"{name} {b * 100 / total:.1f}%", 11.5, "bd", "m")
    return p.render()


if __name__ == "__main__":
    stats = fetch_stats()
    stats["index"] = repo_index()
    GEN.mkdir(parents=True, exist_ok=True)
    (GEN / "stats.svg").write_text(build_stats(stats), encoding="utf-8")
    (GEN / "langs.svg").write_text(build_langs(stats), encoding="utf-8")
    for theme in THEMES:
        (ROOT / "assets" / f"{theme}.svg").write_text(build(theme, stats), encoding="utf-8")
        HEAT_FILES[theme].write_text(build_heatmap(theme, stats), encoding="utf-8")
    print("done:", {k: v for k, v in stats.items() if k not in ("calendar", "langs")})
