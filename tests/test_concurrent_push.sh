#!/bin/bash
# A commit lands on main while the job is running, and the job's push is
# rejected. The job must not lose that commit's work.
#
# The test builds a throwaway origin from this repository, has one clone land a
# catalogue change, then has a second clone (the job) commit its own run and
# retry the push exactly the way .github/workflows/build.yml does. It then
# checks, from a fresh clone of the origin, that the concurrent row is still in
# data/repos.json and in the rendered docs/repos.md.
#
#   tests/test_concurrent_push.sh            # the retry as it is in build.yml
#
# Exit 0 means the concurrent change survived.
set -euo pipefail
SRC=$(cd "$(dirname "$0")/.." && pwd)
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
cd "$WORK"
git clone -q --bare "$SRC" origin.git
git clone -q origin.git job
git clone -q origin.git writer
mkdir -p "$WORK/site/docs/repos" && : > "$WORK/site/docs/repos/index.html"

# a concurrent writer lands a catalogue change on main
cd "$WORK/writer"
python3 - <<'PY'
import json
p = "data/repos.json"
d = json.load(open(p))
planned = [b for s in d["sections"] for b in [s] + s.get("children", [])
           if b["title"].startswith("Open-source contributions, planned")][0]
planned["rows"].insert(0, {"name": "concurrency-test #1",
                           "url": "https://github.com/example/x/issues/1",
                           "type": "Fork", "private": False, "badge": None,
                           "description": "A row that must survive a concurrent job push."})
json.dump(d, open(p, "w"), indent=1, ensure_ascii=False)
open(p, "a").write("\n")
PY
git -c user.name=w -c user.email=w@example.com commit -aqm "writer: add a planned row"
git push -q origin HEAD:main

# the job does its own run and tries to push over it
cd "$WORK/job"
python3 - <<'PY'
import json
p = "data/ledger.json"
d = json.load(open(p))
d["generated_at"] = "2027-01-01T00:00:00+00:00"
json.dump(d, open(p, "w"), indent=2, ensure_ascii=False)
open(p, "a").write("\n")
# the job rewrites the catalogue file it rendered from (a re-serialise)
p = "data/repos.json"
d = json.load(open(p))
json.dump(d, open(p, "w"), indent=2, ensure_ascii=False)
open(p, "a").write("\n")
PY
SITE_PATH="$WORK/site" python3 src/tools/catalogue.py --write >/dev/null 2>&1 || true
git add -A
git -c user.name=j -c user.email=j@example.com commit -qm "job: update"

# the retry exactly as build.yml runs it
for attempt in 1 2 3; do
  if git push -q origin HEAD:main 2>/dev/null; then break; fi
  echo "push rejected (attempt $attempt); taking the remote's catalogue and regenerating"
  git fetch -q origin main
  git reset --mixed origin/main >/dev/null
  git checkout origin/main -- data/repos.json
  SITE_PATH="$WORK/site" python3 src/tools/catalogue.py --write >/dev/null 2>&1 || true
  git add -A
  if git diff --cached --quiet; then break; fi
  git -c user.name=j -c user.email=j@example.com commit -qm "job: update (retry)"
done

cd "$WORK"
git clone -q origin.git check
cd check
python3 - <<'PY'
import json, sys
d = json.load(open("data/repos.json"))
names = [r["name"] for s in d["sections"] for b in [s] + s.get("children", []) for r in b["rows"]]
md = open("docs/repos.md", encoding="utf-8").read()
in_data = "concurrency-test #1" in names
in_doc = "concurrency-test #1" in md
print(f"concurrent row: in data/repos.json={in_data} in docs/repos.md={in_doc}")
print("RESULT:", "PASS" if (in_data and in_doc) else "FAIL")
sys.exit(0 if (in_data and in_doc) else 1)
PY
