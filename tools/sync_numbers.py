#!/usr/bin/env python3
"""Follow the ledger: the numbers in this repo are never typed by hand.

One script reads the three platforms and publishes data/ledger.json in the site
repo; the profile job runs that script, then runs this one against the file it
just wrote (--ledger site/data/ledger.json). Every number here comes from that
one file:

  repos/README.md          the type counts, the project figure, the problems figure
  assets/readme-hero-*.svg the problems chip in the profile hero
  README.md                the hero image's alt text, which repeats the figure

It only rewrites a number it recognises, never guesses. A figure whose digit
count would move the pill it sits in needs a rebuild of the designed block, not
a swap, so that case stops the run instead of quietly leaving the old number in
place: a stale number is the bug this whole chain exists to kill.

  python3 tools/sync_numbers.py            # dry run, prints what would change
  python3 tools/sync_numbers.py --write    # writes the files
"""

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "repos" / "README.md"
PROFILE_README = ROOT / "README.md"
HEROES = [ROOT / "assets" / "readme-hero-light.svg", ROOT / "assets" / "readme-hero-dark.svg"]
LEDGER_URL = ("https://raw.githubusercontent.com/elsayedelmandoh/"
              "elsayedelmandoh.github.io/main/data/ledger.json")


def ledger(path=None):
    if path:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    with urllib.request.urlopen(LEDGER_URL, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def type_counts(text):
    counts = {"Project": 0, "Coursework": 0, "Fork": 0, "Idea": 0, "Profile": 0}
    repositories = merged = 0
    in_contributions = False
    for line in text.splitlines():
        if line.startswith("#"):
            if "open-source contributions" in line.lower():
                in_contributions = True
            elif line.startswith("## "):
                in_contributions = False
            continue
        if not line.startswith("| **["):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2:
            continue
        kind = cells[1]
        counts[kind] = counts.get(kind, 0) + 1
        if kind == "Project":
            if in_contributions:
                merged += 1
            else:
                repositories += 1
    return counts, repositories, merged


def rewrite(text, problems, projects, counts, repositories, merged, warn):
    total = projects
    subs = [
        # By Type line, and the hero-figure sentence that follows it
        (r"By Type: (\d+) Project, (\d+) Coursework, (\d+) Fork, (\d+) Idea and (\d+) Profile\. "
         r"The hero figure of (\d+) projects is the (\d+) repository rows typed Project plus the (\d+) merged pull requests\.",
         lambda m: (f"By Type: {counts['Project']} Project, {counts['Coursework']} Coursework, "
                    f"{counts['Fork']} Fork, {counts['Idea']} Idea and {counts['Profile']} Profile. "
                    f"The hero figure of {total} projects is the {repositories} repository rows typed Project "
                    f"plus the {merged} merged pull requests.")),
        # the hero strip bullet
        (r"- \*\*(\d+) projects\*\* = the (\d+) repository rows typed Project in this file plus the (\d+) rows under",
         lambda m: (f"- **{total} projects** = the {repositories} repository rows typed Project in this file "
                    f"plus the {merged} rows under")),
        # the problems bullet
        (r"- \*\*(\d+) problems solved\*\* = (\d+) on \[LeetCode\]\([^)]+\) plus (\d+) on \[HackerRank\]\([^)]+\) plus (\d+) on \[Deep-ML\]\([^)]+\)",
         lambda m: (f"- **{problems['total']} problems solved** = {problems['leetcode']} on [LeetCode]"
                    f"(https://leetcode.com/u/elsayedelmandoh7/) plus {problems['hackerrank']} on [HackerRank]"
                    f"(https://www.hackerrank.com/profile/elsayedelmandoh7) plus {problems['deepml']} on "
                    f"[Deep-ML](https://github.com/elsayedelmandoh/deep-ml)")),
        # the deep-ml row
        (r"Python problem solving: (\d+) solutions across LeetCode \((\d+)\), HackerRank \((\d+)\) and Deep-ML \((\d+)\)",
         lambda m: (f"Python problem solving: {problems['total']} solutions across LeetCode "
                    f"({problems['leetcode']}), HackerRank ({problems['hackerrank']}) and "
                    f"Deep-ML ({problems['deepml']})")),
    ]
    out = text
    for pattern, fn in subs:
        out, n = re.subn(pattern, fn, out, count=1)
        if n != 1:
            warn(f"repos/README.md: pattern not found, left alone: {pattern[:60]}...")
    return out


def rewrite_hero(svg, problems, warn):
    out = svg
    m = re.search(r"(font-family=\"Fraunces\"[^>]*>)(\d+)(</text>\s*<text[^>]*>problems solved)", out)
    if not m:
        warn("hero svg: the problems chip is not where it was, left alone")
        return out
    old, new = m.group(2), str(problems["total"])
    if len(old) != len(new):
        raise SystemExit(f"hero svg: {old} -> {new} changes the pill width; the block needs a "
                         "rebuild, not a swap. Nothing was written.")
    out = out.replace(m.group(0), m.group(1) + new + m.group(3), 1)
    return re.sub(r"\d+ problems solved", f"{new} problems solved", out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--ledger", help="read a local ledger.json instead of the published one")
    args = ap.parse_args()

    warnings = []
    warn = lambda msg: warnings.append(msg)  # noqa: E731

    led = ledger(args.ledger)
    problems = led["problems"]

    text = README.read_text(encoding="utf-8")
    counts, repositories, merged = type_counts(text)
    projects = repositories + merged
    if led.get("projects", {}).get("total") not in (None, projects):
        warn(f"ledger says {led['projects']['total']} projects, this file counts {projects}; "
             "the file wins for project rows, fix the classification there")
    new_text = rewrite(text, problems, projects, counts, repositories, merged, warn)

    print(f"ledger: problems {problems} projects {projects} ({repositories} + {merged})")
    print(f"repos/README.md: {'changed' if new_text != text else 'unchanged'}")

    alt_before = PROFILE_README.read_text(encoding="utf-8")
    alt_after, alt_n = re.subn(r"\d+ problems solved", f"{problems['total']} problems solved", alt_before)
    if not alt_n:
        warn("README.md: no 'problems solved' figure in the hero alt text, left alone")
    print(f"README.md: {'changed' if alt_after != alt_before else 'unchanged'}")

    hero_changes = {}
    for path in HEROES:
        svg = path.read_text(encoding="utf-8")
        new_svg = rewrite_hero(svg, problems, warn)
        if new_svg != svg:
            hero_changes[path] = new_svg
        print(f"{path.name}: {'changed' if new_svg != svg else 'unchanged'}")

    for w in warnings:
        print("WARN", w)

    if args.write:
        if new_text != text:
            README.write_text(new_text, encoding="utf-8")
        if alt_after != alt_before:
            PROFILE_README.write_text(alt_after, encoding="utf-8")
        for path, svg in hero_changes.items():
            path.write_text(svg, encoding="utf-8")
        print("written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
