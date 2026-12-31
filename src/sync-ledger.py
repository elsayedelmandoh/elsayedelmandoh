#!/usr/bin/env python3
"""One ledger, every surface.

This repository holds the ledger: the numbers the profile card, the site hero and
the bot answers quote are read here, once, from the platforms that own them, and
written to data/ledger.json in this repository. Everything else is rewritten
from that file in the same run:

  data/ledger.json                        the published ledger (source of truth, this repo)
  <site>/docs/index.html                  the hero strip: projects and problems
  <site>/docs/data/elsayed-profile.json   the bot answers that carry a number
  <site>/docs/js/ask-bot.js               the ?v= on the corpus, bumped so Pages serves it

The site is a consumer: the profile job checks it out (SITE_PATH), this script
patches it and pushes the commit there, and the workflow commits data/ledger.json
here afterwards. One read of the platforms, one ledger, both surfaces, one job.

Sources, and what each one can prove:
  leetcode    public GraphQL, read every run                       -> the account's own count
  hackerrank  deep-ml/INDEX.md distinct challenge slugs, read every run,
              with the platform's own solved list as a cross-check
  deep-ml     api.deep-ml.com/user/<uid>, read every run            -> the platform's own lists

If a platform cannot be read the run stops before it writes anything: the
published number then stays at its last value on every surface, and nothing
claims it moved. Nothing here is dated: a date next to the number only tells a
visitor the number is old.

Usage:
  python3 src/sync-ledger.py                     # dry run, prints what would change
  SITE_PATH=site python3 src/sync-ledger.py --push       # writes, commits and pushes the site
"""

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # this repo: the ledger lives here
SITE = Path(os.environ.get("SITE_PATH") or ROOT / "site").resolve()   # the site checkout
LEDGER = ROOT / "data" / "ledger.json"
INDEX = SITE / "docs" / "index.html"
CORPUS = SITE / "docs" / "data" / "elsayed-profile.json"
BOT = SITE / "docs" / "js" / "ask-bot.js"

LEETCODE_USER = "elsayedelmandoh7"
HACKERRANK_USER = "elsayedelmandoh7"
DEEPM_UID = "u4AHY6TYheUTK9Xx8jjklFerg533"
DEEPM_REPO = "elsayedelmandoh/deep-ml"
INDEX_URL = f"https://raw.githubusercontent.com/{DEEPM_REPO}/main/INDEX.md"
HACKERRANK_SOLVED = ("https://www.hackerrank.com/rest/hackers/"
                     f"{HACKERRANK_USER}/recent_challenges?limit=100")
PROFILE_REPO = ("elsayedelmandoh", "elsayedelmandoh")

# The one problem kept in two languages: Simple Array Sum, in C++ and in Python.
# Used only for the sanity check against the repo index, never for the count.
KNOWN_DUPLICATES = {"simple-array-sum": 2}

# Static figures, kept here so the ledger is complete in one file.
STUDENTS = {"imssg": 200, "huawei": 30}
CERTIFICATES = 52
STARTED_WORK = datetime(2024, 9, 1, tzinfo=timezone.utc)


def http(url, data=None, headers=None, timeout=25):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def leetcode():
    body = json.dumps({
        "query": "query($u:String!){matchedUser(username:$u){submitStatsGlobal{acSubmissionNum{difficulty count}}}}",
        "variables": {"u": LEETCODE_USER},
    }).encode()
    raw = http("https://leetcode.com/graphql", data=body, headers={
        "Content-Type": "application/json",
        "Referer": f"https://leetcode.com/u/{LEETCODE_USER}/",
        "User-Agent": "Mozilla/5.0",
    })
    nums = json.loads(raw)["data"]["matchedUser"]["submitStatsGlobal"]["acSubmissionNum"]
    return {n["difficulty"].lower(): n["count"] for n in nums}


def deepml():
    raw = http(f"https://api.deep-ml.com/user/{DEEPM_UID}", headers={"User-Agent": "Mozilla/5.0"})
    d = json.loads(raw)
    parts = {
        "problems": len(d.get("solvedProblems") or []),
        "labs": len(d.get("solvedLabs") or []),
        "math": len(d.get("solvedMathProblems") or []),
        "intuition": len(d.get("solvedIntuition") or []),
    }
    parts["total"] = sum(parts.values())
    if not parts["total"]:
        raise RuntimeError("deep-ml: the profile returned no solved items")
    return parts


def hackerrank():
    """The solved figure, from the solution index in the problem-solving repository.

    A problem solved in two languages is one problem, so the count is distinct
    challenge slugs under hackerrank/ in deep-ml/INDEX.md, never the file count.
    The index is read here, at run time, so the number is never typed by hand and
    cannot sit at an old value.

    HackerRank publishes no total of its own, so its solved list is read too, as a
    cross-check: the list runs one or two below the index because the repository
    files some solutions under a challenge's older slug, and one challenge on the
    platform has no file here yet. A wider gap is news and the run says so.
    """
    slugs = {}
    files = 0
    text = http(INDEX_URL)
    for m in re.finditer(r"\[[^\]]+\]\((hackerrank/[^)]+)\)", text):
        path = m.group(1)
        slug = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        slugs.setdefault(slug, []).append(path)
        files += 1
    if not slugs:
        raise RuntimeError("hackerrank: no slugs read from deep-ml/INDEX.md; the index may have moved")

    live = None
    try:
        seen, cursor, complete = [], None, False
        for _ in range(80):
            url = HACKERRANK_SOLVED
            if cursor:
                url += "&cursor=" + urllib.parse.quote(cursor)
            page = json.loads(http(url, headers={"User-Agent": "Mozilla/5.0"}))
            models = page.get("models") or []
            seen.extend(m["ch_slug"] for m in models)
            if page.get("last_page") or not models:
                complete = True
                break
            cursor = page.get("cursor")
            if not cursor:
                break
        live = len(set(seen)) if complete and seen else None
        if live is None:
            print("  hackerrank: the platform solved list did not read to the end "
                  "(cross-check skipped)", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001
        print(f"  hackerrank: the platform solved list is unreadable (cross-check skipped): {exc}",
              file=sys.stderr)

    badges = {}
    try:
        raw = http(f"https://www.hackerrank.com/rest/hackers/{HACKERRANK_USER}/badges",
                   headers={"User-Agent": "Mozilla/5.0"})
        badges = {b["badge_type"]: b.get("solved", 0) for b in json.loads(raw).get("models", [])}
    except Exception as exc:  # noqa: BLE001
        print(f"  hackerrank: badges unreadable (cross-check skipped): {exc}", file=sys.stderr)

    twice = {slug: paths for slug, paths in slugs.items() if len(paths) > 1}
    return {"total": len(slugs), "read": True, "files": files, "twice": twice,
            "duplicates": files - len(slugs), "live": live,
            "badge_total": sum(badges.values()), "badges": badges}


def profile_index():
    """Project rows and merged pull requests, from data/repos.json.

    The catalogue's structured file is the one place these rows live, so the
    figure is counted from it rather than parsed back out of the rendered doc:
    a row with no link (a private repository) is still a row.
    """
    owner, repo = PROFILE_REPO
    data = json.loads(http(f"https://raw.githubusercontent.com/{owner}/{repo}/main/data/repos.json"))
    repositories = merged = 0
    for section in data["sections"]:
        for block in [section] + section.get("children", []):
            is_merged = block["title"].lower().startswith("open-source contributions, merged")
            for row in block["rows"]:
                if row.get("type") != "Project":
                    continue
                if is_merged:
                    merged += 1
                else:
                    repositories += 1
    return {"repositories": repositories, "merged": merged, "total": repositories + merged}


def github_repos():
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("ACCESS_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    raw = http(f"https://api.github.com/users/{PROFILE_REPO[0]}", headers=headers)
    return json.loads(raw)


EN_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
           "fifteen sixteen seventeen eighteen nineteen").split()
EN_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def en_words(n):
    if n < 20:
        return EN_ONES[n]
    if n < 100:
        return EN_TENS[n // 10] + ("-" + EN_ONES[n % 10] if n % 10 else "")
    if n < 1000:
        head = EN_ONES[n // 100] + " hundred"
        rest = n % 100
        return head + (" and " + en_words(rest) if rest else "")
    return str(n)


AR_HUNDREDS = {1: "مية", 2: "ميتين", 3: "تلتمية", 4: "ربعمية", 5: "خمسمية",
               6: "ستمية", 7: "سبعمية", 8: "تمنمية", 9: "تسعمية"}
AR_TENS = {2: "عشرين", 3: "تلاتين", 4: "أربعين", 5: "خمسين", 6: "ستين", 7: "سبعين",
           8: "تمانين", 9: "تسعين"}
AR_ONES = {1: "واحد", 2: "اتنين", 3: "تلاتة", 4: "أربعة", 5: "خمسة", 6: "ستة",
           7: "سبعة", 8: "تمانية", 9: "تسعة"}


def ar_words(n):
    if n < 100:
        return ar_words_small(n)
    head = AR_HUNDREDS.get(n // 100, str(n // 100))
    rest = n % 100
    return head + (" " + ar_words_small(rest) if rest else "")


def ar_words_small(n):
    if n < 10:
        return AR_ONES.get(n, str(n))
    if n < 20:
        return {10: "عشرة", 11: "حداشر", 12: "اتناشر", 13: "تلاتاشر", 14: "أربعتاشر",
                15: "خمستاشر", 16: "ستاشر", 17: "سبعتاشر", 18: "تمنتاشر",
                19: "تسعتاشر"}.get(n, str(n))
    tens, unit = divmod(n, 10)
    if unit:
        return AR_ONES[unit] + " و" + AR_TENS[tens]
    return AR_TENS[tens]


def build_ledger():
    print("reading the platforms")
    lc = leetcode()
    hr = hackerrank()
    dm = deepml()
    idx = profile_index()
    try:
        gh = github_repos()
    except Exception as exc:  # noqa: BLE001
        previous = None
        if LEDGER.exists():
            try:
                previous = (json.loads(LEDGER.read_text(encoding="utf-8")).get("repositories") or {}).get("public")
            except Exception:
                previous = None
        if previous is None:
            raise
        print(f"  repositories: the GitHub API is unreadable ({exc}); keeping the last "
              f"published count, {previous}")
        gh = {"public_repos": previous}

    problems = {}
    problems["leetcode"] = lc["all"]
    problems["hackerrank"] = hr["total"]
    problems["deepml"] = dm["total"]
    problems["total"] = problems["leetcode"] + problems["hackerrank"] + problems["deepml"]

    print(f"  leetcode:   {lc['all']} (easy {lc['easy']}, medium {lc['medium']}, hard {lc['hard']})")
    print(f"  hackerrank: {hr['total']} distinct challenges in the solution index "
          f"({hr['files']} files); the platform's solved list has {hr['live']}")
    print(f"  deep-ml:    {dm['total']} ({dm['problems']} problems + {dm['labs']} labs "
          f"+ {dm['math']} math + {dm['intuition']} intuition)")
    print(f"  total:      {problems['total']}")

    expected = sum(count - 1 for count in KNOWN_DUPLICATES.values())
    if hr["files"] - hr["total"] != expected:
        print(f"  ALARM hackerrank: {hr['files']} files against {hr['total']} slugs, "
              f"{hr['files'] - hr['total']} extra; only {expected} is known")
    if hr["live"] is not None and abs(hr["total"] - hr["live"]) > 2:
        print(f"  ALARM hackerrank: the index says {hr['total']}, the platform's solved list "
              f"{hr['live']}; one of the two has moved away from the other")

    now = datetime.now(timezone.utc)
    years = (now - STARTED_WORK).days / 365.25

    return {
        "generated_at": now.replace(microsecond=0).isoformat(),
        "problems": problems,
        "problems_detail": {
            "leetcode": {k: v for k, v in lc.items()},
            "deepml": {**dm, "source": "api.deep-ml.com, read every run"},
            "hackerrank": {"published": hr["total"], "read": True,
                           "source": "deep-ml/INDEX.md distinct challenge slugs, read every run; "
                                     "hackerrank.com's solved list is the cross-check",
                           "why": "a problem solved in two languages is one problem, so the count "
                                  "is distinct challenge slugs, never the file count",
                           "index_slugs": hr["total"], "files": hr["files"],
                           "live_list": hr["live"],
                           "twice": sorted(hr["twice"]),
                           "badge_total": hr["badge_total"], "badges": hr["badges"],
                           "note": "deep-ml/INDEX.md lists the solutions kept in the repository, "
                                   "some under a challenge's older slug; it is a cross-check, "
                                   "never the published count"},
        },
        "projects": idx,
        "repositories": {"public": gh.get("public_repos")},
        "students": {"total": sum(STUDENTS.values()), **STUDENTS},
        "certificates": CERTIFICATES,
        "years": {"total": int(years), "display": "2+"},
    }


def patch_index(html, ledger):
    p = ledger["problems"]
    proj = ledger["projects"]
    out = html
    out, n1 = re.subn(
        r'(<span class="ledger__v"><span data-count=")\d+(">)\d+(</span></span>\s*'
        r'<span class="ledger__l[^"]*">Projects built )\d+(<br>Open-source contributions )\d+',
        lambda m: f"{m.group(1)}{proj['total']}{m.group(2)}{proj['total']}{m.group(3)}"
                  f"{proj['repositories']}{m.group(4)}{proj['merged']}", out)
    out, n2 = re.subn(
        r'(<span class="ledger__v"><span data-count=")\d+(">)\d+(</span></span>\s*'
        r'<span class="ledger__l">Problems solved<br>LeetCode )\d+(<br>HackerRank )\d+(<br>deep-ml )\d+',
        lambda m: f"{m.group(1)}{p['total']}{m.group(2)}{p['total']}{m.group(3)}"
                  f"{p['leetcode']}{m.group(4)}{p['hackerrank']}{m.group(5)}{p['deepml']}", out)
    if n1 != 1 or n2 != 1:
        raise SystemExit(f"index.html: expected one projects cell and one problems cell, got {n1} and {n2}")
    return out


def patch_corpus(corpus, ledger):
    p, proj = ledger["problems"], ledger["projects"]
    by_id = {a["id"]: a for a in corpus["answers"]}

    row = by_id["how-many-problems-have-you-solved"]
    row["en"] = (f"{en_words(p['total']).capitalize()}, across three platforms: {p['leetcode']} on LeetCode, "
                 f"{p['hackerrank']} on HackerRank and {p['deepml']} on Deep-ML. The solutions live in the "
                 "problem-solving repository, and the running total is read from the three platforms.")
    row["ar"] = (f"{ar_words(p['total'])} مسألة على تلات منصات: {p['leetcode']} على LeetCode، "
                 f"و{p['hackerrank']} على HackerRank، و{p['deepml']} على Deep-ML. الحلول في ريبو حل المشاكل، "
                 "والرقم بيتقرأ من التلات منصات.")

    for rid, en_head, ar_head in (
        ("qa-code",
         "GitHub, and {total_en} projects are built so far: {repos_en} repositories and {merged_en} merged pull requests. ",
         "على GitHub، و{total} مشروع مبني لحد دلوقتي: {repos} ريبو و{merged} pull requests مدموجة. "),
        ("projects",
         "{total_en} projects built: {repos_en} repositories and {merged_en} merged pull requests, ",
         "{total} مشروع: {repos} ريبو و{merged} pull requests مدموجة، "),
    ):
        a = by_id[rid]
        vals = {
            "total": proj["total"], "repos": proj["repositories"], "merged": proj["merged"],
            "total_en": en_words(proj["total"]), "repos_en": en_words(proj["repositories"]),
            "merged_en": en_words(proj["merged"]),
        }
        a["en"] = re.sub(r"^.*?(?=Forty-three of them|forty-three of them)", en_head.format(**vals), a["en"], count=1)
        a["ar"] = re.sub(r"^.*?(?=43 منهم)", ar_head.format(**vals), a["ar"], count=1)
        if rid == "projects":
            a["en"] = a["en"][:1].upper() + a["en"][1:]
        if "Forty-three" not in a["en"] and "forty-three" not in a["en"]:
            raise SystemExit(f"corpus row {rid}: the tail marker moved, refusing to rewrite blind")
        if "43 منهم" not in a["ar"]:
            raise SystemExit(f"corpus row {rid}: the Arabic tail marker moved, refusing to rewrite blind")
    return corpus


def bump_corpus_version(text):
    m = re.search(r"elsayed-profile\.json\?v=(\d+)", text)
    if not m:
        raise SystemExit("js/ask-bot.js: the corpus version is not where it was")
    return text.replace(m.group(0), f"elsayed-profile.json?v={int(m.group(1)) + 1}")


def main():
    ap = argparse.ArgumentParser(description="Read the platforms, write one ledger, rewrite every surface from it")
    ap.add_argument("--push", action="store_true", help="commit and push (default: dry run)")
    args = ap.parse_args()

    try:
        ledger = build_ledger()
    except Exception as exc:  # noqa: BLE001
        print(f"the platforms could not be read: {exc}", file=sys.stderr)
        print("nothing was written: the published number stays where it is", file=sys.stderr)
        return 1

    print(json.dumps({k: ledger[k] for k in ("problems", "projects", "repositories")}, ensure_ascii=False))
    if not INDEX.exists():
        print(f"the site checkout is not at {SITE}: set SITE_PATH to the checkout", file=sys.stderr)
        return 1

    index_before = INDEX.read_text(encoding="utf-8")
    index_after = patch_index(index_before, ledger)

    corpus_before = json.loads(CORPUS.read_text(encoding="utf-8"))
    corpus_after = patch_corpus(json.loads(json.dumps(corpus_before)), ledger)

    bot_before = BOT.read_text(encoding="utf-8")
    bot_after = bump_corpus_version(bot_before) if corpus_after != corpus_before else bot_before

    ledger_text = json.dumps(ledger, indent=2, ensure_ascii=False) + "\n"
    ledger_changed = True
    if LEDGER.exists():
        try:
            old = json.loads(LEDGER.read_text(encoding="utf-8"))
            new_cmp = {k: v for k, v in ledger.items() if k != "generated_at"}
            old_cmp = {k: v for k, v in old.items() if k != "generated_at"}
            ledger_changed = old_cmp != new_cmp
        except Exception:
            ledger_changed = True

    changed = []
    if ledger_changed:
        changed.append("data/ledger.json")
    if index_after != index_before:
        changed.append("docs/index.html")
    if corpus_after != corpus_before:
        changed.append("docs/data/elsayed-profile.json")
    if bot_after != bot_before:
        changed.append("docs/js/ask-bot.js")
    print("changed:", ", ".join(changed) or "nothing")

    if not args.push:
        print("dry run: nothing written")
        return 0

    LEDGER.write_text(ledger_text, encoding="utf-8")
    INDEX.write_text(index_after, encoding="utf-8")
    CORPUS.write_text(json.dumps(corpus_after, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    BOT.write_text(bot_after, encoding="utf-8")

    # The site also carries pages this script did not render (the repos page is
    # rendered from data/repos.json before this runs), so the decision to commit
    # is what git has staged, not this script's own list of changed files.
    subprocess.run(["git", "add", "docs/index.html", "docs/data/elsayed-profile.json",
                    "docs/js/ask-bot.js", "docs/repos/index.html"],
                   cwd=SITE, check=True)
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=SITE).returncode == 0:
        print("nothing to commit in the site")
        return 0
    subprocess.run(["git", "-c", "user.name=Elsayed Elmandoh", "-c", "user.email=elsayedelmandoh7@gmail.com",
                    "commit", "-m",
                    f"Ledger: {ledger['problems']['total']} problems, {ledger['projects']['total']} projects"],
                   cwd=SITE, check=True)
    # Another writer can land a commit on the site while this runs. The files
    # this script touches are generated, so on a conflict the fresh copy wins and
    # the push is retried on top of whatever arrived.
    for attempt in range(1, 4):
        if subprocess.run(["git", "push", "origin", "HEAD:main"], cwd=SITE).returncode == 0:
            break
        print(f"  site push rejected (attempt {attempt}); rebasing on the remote and retrying")
        # A plain pull conflicts when the remote deleted a file this checkout
        # still has, which is what happens when someone edits the site while the
        # job runs. Reset onto the remote and stage the generated files again:
        # they are ours to write, and the remote's other changes are kept.
        subprocess.run(["git", "fetch", "origin", "main"], cwd=SITE, check=True)
        subprocess.run(["git", "reset", "--mixed", "origin/main"], cwd=SITE, check=True)
        subprocess.run(["git", "add", "docs/index.html", "docs/data/elsayed-profile.json",
                        "docs/js/ask-bot.js", "docs/repos/index.html"], cwd=SITE, check=True)
        if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=SITE).returncode != 0:
            subprocess.run(["git", "-c", "user.name=Elsayed Elmandoh",
                            "-c", "user.email=elsayedelmandoh7@gmail.com", "commit", "-m",
                            f"Ledger: {ledger['problems']['total']} problems, {ledger['projects']['total']} projects"],
                           cwd=SITE, check=True)
    else:
        raise SystemExit("the site push failed three times; the site keeps its last number")
    print(f"site pushed; the ledger is at {LEDGER}, for this repo's own commit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
