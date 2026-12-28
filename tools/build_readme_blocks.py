"""writes the designed readme section blocks into assets/ (stdlib + PIL for measuring only).

one block per section, 880 wide, dark and light variants, same tokens as
readme-hero / readme-about / readme-projects: Fraunces + IBM Plex, gold #D2A75A,
card borders rgba(244,239,228,.12), rx 22 frame, rx 14 cards.

the fonts are the exact @font-face blobs already embedded in readme-hero-dark.svg,
so every block carries the same type as the approved ones.

the badge svgs are fetched from shields.io once and cached in a temp dir.

needs Pillow for text measurement: pip install Pillow

usage: python3 tools/build_readme_blocks.py   # writes the 12 blocks the README uses
"""

import base64
import hashlib
import re
import tempfile
import textwrap
import urllib.request
from pathlib import Path

from PIL import ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
W = 880
PAD = 24
CARD_W = W - 2 * PAD
TEXT_X = PAD + 30
RIGHT = W - PAD - 20

# ---------------------------------------------------------------- fonts
_hero = (ASSETS / "readme-hero-dark.svg").read_text(encoding="utf-8")
FACES = "\n".join(re.findall(r"@font-face\{[^}]+\}", _hero))
_BLOBS = {
    (fam, int(wt)): b64
    for fam, wt, b64 in re.findall(
        r"@font-face\{font-family:'([^']+)';font-style:normal;font-weight:(\d+);"
        r"src:url\(data:font/ttf;base64,([A-Za-z0-9+/=]+)\)",
        _hero,
    )
}
_FONTS = {}
for (fam, wt), b64 in _BLOBS.items():
    p = Path("/tmp/_face_%s_%d.ttf" % (fam.replace(" ", ""), wt))
    if not p.exists():
        p.write_bytes(base64.b64decode(b64))
    _FONTS[(fam, wt)] = str(p)


def tw(t, fam, size, weight=400, ls=0.0):
    """measured advance width in px, letter-spacing included."""
    f = ImageFont.truetype(_FONTS[(fam, weight)], int(size * 10))
    return f.getlength(t) / 10.0 + ls * len(t)


def wrap(t, fam, size, maxw, weight=400, ls=0.0):
    words, lines, cur = t.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if tw(trial, fam, size, weight, ls) <= maxw or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


# ---------------------------------------------------------------- palettes
DARK = dict(
    page="#0E0D0A", card="#15130E", stroke="rgba(244,239,228,0.12)",
    ink="#F4EFE4", muted="#9A9282", body="#CFC7B6", gold="#D2A75A",
    link="#E4C185", chip="rgba(244,239,228,0.28)", hair="rgba(244,239,228,0.10)",
)
LIGHT = dict(
    page="#F7F2E6", card="#FCF9F1", stroke="rgba(22,33,31,0.16)",
    ink="#16211F", muted="#6C7A75", body="#3B4A46", gold="#8A6618",
    link="#7A5A12", chip="rgba(22,33,31,0.28)", hair="rgba(22,33,31,0.12)",
)


class Block:
    def __init__(self, height, label, pal, frame=True):
        self.h = height
        self.label = label
        self.p = pal
        self.parts = []
        if frame:
            self.parts.append(
                f'<rect x="0.5" y="0.5" width="{W - 1}.0" height="{height - 1}.0" '
                f'rx="22" fill="{pal["page"]}" stroke="{pal["stroke"]}" stroke-width="1"/>'
            )

    def rect(self, x, y, w, h, fill, rx=14, stroke=None, sw=1, opacity=None):
        s = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ""
        o = f' opacity="{opacity}"' if opacity is not None else ""
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'rx="{rx}" fill="{fill}"{s}{o}/>'
        )

    def line(self, x1, y1, x2, y2, color, sw=1):
        self.parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{color}" stroke-width="{sw}"/>'
        )

    def text(self, x, y, t, fam="IBM Plex Sans", size=12, color=None, weight=400,
             ls=0.0, anchor="start", maxw=None):
        color = color or self.p["body"]
        t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        wd = tw(t.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">"),
                fam, size, weight, ls)
        lo = {"start": x, "middle": x - wd / 2, "end": x - wd}[anchor]
        assert lo >= 2 and lo + wd <= W - 2, f"overflow {W}px: {t!r} ({lo:.0f}..{lo + wd:.0f})"
        if maxw:
            assert wd <= maxw + 0.5, f"text wider than {maxw}: {t!r} {wd:.0f}"
        a = "" if anchor == "start" else f' text-anchor="{anchor}"'
        lss = f' letter-spacing="{ls}"' if ls else ""
        wt = f' font-weight="{weight}"' if weight != 400 else ""
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{fam}" font-size="{size}"{wt} '
            f'fill="{color}"{lss}{a}>{t}</text>'
        )
        return wd

    def eyebrow(self, x, y, t, color=None):
        return self.text(x, y, t, "IBM Plex Mono", 9, color or self.p["gold"], 500, 2.0)

    def chip(self, x, y, label, h=26, size=9.5, pad=12):
        wd = tw(label, "IBM Plex Mono", size, 500, 1.2) + 2 * pad
        self.rect(x, y, wd, h, "none", h / 2, self.p["chip"], 1)
        self.text(x + wd / 2, y + h / 2 + size * 0.35, label, "IBM Plex Mono", size,
                  self.p["ink"], 500, 1.2, "middle")
        return wd

    def image(self, x, y, href, w, h, alt):
        self.parts.append(
            f'<image x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'preserveAspectRatio="none" href="{href}" aria-label="{alt}"/>'
        )

    def render(self):
        return (
            "<?xml version='1.0' encoding='UTF-8'?>\n"
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{self.h:g}" '
            f'viewBox="0 0 {W} {self.h:g}" role="img" aria-label="{esc_attr(self.label)}">\n'
            f"<title>{esc_text(self.label)}</title>\n<style>\n{FACES}\n</style>\n"
            + "\n".join(self.parts)
            + "\n</svg>\n"
        )


def esc_attr(t):
    return (t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#x27;"))


def esc_text(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def save(name, blk):
    (ASSETS / name).write_text(blk.render(), encoding="utf-8")


# ================================================================ PROJECTS
# (eyebrow, repo, description, result) - the cards the README shows, in order.
PROJECTS = [
    ("RETRIEVAL", "arabic-hybrid-rag",
     "Bilingual Arabic retrieval: BM25 and bge-m3 fused with RRF, a cross-encoder reranker and an "
     "abstention gate, then ALLaM-7B answering with numbered citations.",
     "Recall@5 0.875 with reranking against 0.844 for BM25 alone, abstention 1.000 on unanswerable "
     "questions"),
    ("VOICE AGENT", "egyptian-dialect-agent",
     "A fully local Egyptian Arabic voice agent on CPU, speech in to speech out: faster-whisper hears "
     "the question, a Jais-3-7B loop with three local tools answers, tiny-voca speaks it back.",
     "Karnak 81.2% against Jais 59.2% on 20 Egyptian prompts, 9 of 12 tool checks passed"),
    ("SPEECH BENCHMARK", "arabic-multidialect-tts",
     "An Arabic text-to-speech benchmark across dialects: the same fixed line set run through 30+ "
     "models over seven Arabic varieties.",
     "30+ models, a fixed 84-line set over 7 Arabic varieties, per-dialect CER, WER and RTF"),
    # no RESULT line: the repo's only backtest figure is a miss against its own pre-registered target
    # (1 of 6 real check cases detected, 0 of 6 at the frozen cutoff, target 5), so the card carries
    # the description and the link and claims nothing.
    ("GEOSPATIAL", "spaceeye-geoai",
     "A smart-city inspection observatory: free public satellite data and published developer "
     "statements feed three clocks (K2, K3, K6); the worst signal sets the priority of the 12 coded R7 "
     "compounds. A Streamlit dashboard and a hybrid RAG chatbot present the list.",
     None),
]

CARD_H = 219
CARD_GAP = 13
DESC_W = 377      # measured against the approved six-card block, so the breaks hold
RESULT_W = 365


class CardBlock(Block):
    """the projects block carries no font-weight attributes and keeps letter-spacing on
    every run; match it exactly so a card count change moves nothing else."""

    def rect(self, x, y, w, h, fill, rx=14, stroke=None, sw=1, opacity=None):
        o = f' opacity="{opacity}"' if opacity is not None else ""
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'rx="{rx}" fill="{fill}" stroke="{stroke or "none"}" stroke-width="{sw}"{o}/>'
        )

    def text(self, x, y, t, fam="IBM Plex Sans", size=12, color=None, weight=400,
             ls=0.0, anchor="start", maxw=None):
        color = color or self.p["body"]
        t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        wd = tw(t.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">"),
                fam, size, weight, ls)
        lo = {"start": x, "middle": x - wd / 2, "end": x - wd}[anchor]
        assert lo >= 2 and lo + wd <= W - 2, f"overflow {W}px: {t!r} ({lo:.0f}..{lo + wd:.0f})"
        a = "" if anchor == "start" else f' text-anchor="{anchor}"'
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{fam}" font-size="{size}" '
            f'fill="{color}" letter-spacing="{ls}"{a}>{t}</text>'
        )
        return wd


WORDS = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight"}


def projects(pal):
    cw = (CARD_W - CARD_GAP) / 2
    rows = (len(PROJECTS) + 1) // 2
    height = PAD + rows * CARD_H + (rows - 1) * CARD_GAP + PAD
    b = CardBlock(height, f"{WORDS[len(PROJECTS)]} projects with the result each produced: "
                          + ", ".join(t for _e, t, _d, _r in PROJECTS) + ".", pal)
    cards = []
    for i, (eyebrow, title, desc, result) in enumerate(PROJECTS):
        r, c = divmod(i, 2)
        x = PAD + c * (cw + CARD_GAP)
        y = PAD + r * (CARD_H + CARD_GAP)
        dlines = wrap(desc, "IBM Plex Sans", 12, DESC_W)
        rlines = wrap(result, "IBM Plex Sans", 12, RESULT_W) if result else []
        ty = y + 80 + 16 * len(dlines)
        by = ty - 16 + 20
        link_y = by + 28 + 15 * (len(rlines) - 1) + 29 if rlines else ty - 16 + 29
        cards.append([r, x, y, i, eyebrow, title, dlines, rlines, by, link_y])
    # a row shares one link baseline, so a card without a result still lines up with its neighbour
    for row in range(rows):
        base = max(c[9] for c in cards if c[0] == row)
        for c in cards:
            if c[0] == row:
                c[9] = base
    for r, x, y, i, eyebrow, title, dlines, rlines, by, link_y in cards:
        b.rect(x, y, cw, CARD_H, pal["card"], 14, pal["stroke"])
        b.text(x + 16, y + 28, f"{i + 1:02d} · {eyebrow}", "IBM Plex Mono", 9, pal["muted"], 500, 1.7)
        b.text(x + 16, y + 56, title, "Fraunces", 18, pal["ink"], 600, -0.2)
        ty = y + 80
        for ln in dlines:
            b.text(x + 16, ty, ln, "IBM Plex Sans", 12, pal["body"])
            ty += 16
        if rlines:
            b.rect(x + 16, by, 2, 15 * len(rlines) + 8, pal["gold"], 0)
            b.text(x + 28, by + 10, "RESULT", "IBM Plex Mono", 8.5, pal["gold"], 500, 1.8)
            ry = by + 28
            for ln in rlines:
                b.text(x + 28, ry, ln, "IBM Plex Sans", 12, pal["ink"])
                ry += 15
        b.text(x + 16, link_y, "github.com/elsayedelmandoh/" + title, "IBM Plex Mono", 9.5,
               pal["link"], 500, 0.2)
    return b


# ================================================================ OPEN SOURCE
PRS = [
    ("shamy-arabic-nlp", "#474", "13 DEC 2026",
     "Twelve everyday Egyptian words now spell from the lexicon instead of the letter rules."),
    ("shamy-arabic-nlp", "#476", "13 DEC 2026",
     "Six more everyday words the letter rules got wrong."),
    ("shamy-arqam", "#8", "13 DEC 2026",
     "find_digits() returns every digit in a string with its position and digit system, and "
     "digit_style() is rebuilt on top of it."),
    ("openhalal", "#64", "13 DEC 2026",
     "An Arabic negation exception, so \"contains no pork\" and \"alcohol-free\" stop raising alarms. "
     "Credited in the project's README and changelog."),
    ("ofinTech-Desk", "#140", "13 DEC 2026",
     "Arabic is folded once before the search runs, so a word is found however it was written. "
     "508 lines added, 13 removed across 8 files."),
]


def opensource(pal):
    body_w = 640
    rows, y = [], PAD + 18
    for repo, pr, date, desc in PRS:
        dlines = wrap(desc, "IBM Plex Sans", 11.5, body_w)
        h = 22 + len(dlines) * 16 + 20
        rows.append((y, h, repo, pr, date, dlines))
        y += h
    height = y + 14
    b = Block(height, "Five merged pull requests: shamy-arabic-nlp #474 and #476, shamy-arqam #8, "
                      "openhalal #64 and ofinTech-Desk #140, all merged on 13 Dec 2026.", pal)
    b.rect(PAD, PAD, CARD_W, height - 2 * PAD, pal["card"], 14, pal["stroke"])
    for i, (y, h, repo, pr, date, dlines) in enumerate(rows):
        if i:
            b.line(PAD + 18, y, PAD + CARD_W - 18, y, pal["hair"], 1)
        b.text(PAD + 18, y + 20, repo, "Fraunces", 15, pal["ink"], 600, -0.2)
        b.text(RIGHT, y + 19, f"{pr} · {date}", "IBM Plex Mono", 9, pal["gold"], 500, 1.5, "end")
        ty = y + 40
        for ln in dlines:
            b.text(PAD + 18, ty, ln, "IBM Plex Sans", 11.5, pal["body"])
            ty += 16
    return b


# ================================================================ GITHUB
def github(pal):
    h = 132
    b = Block(h, "GitHub activity: numbers, streak, contribution heatmap, snake and languages, "
                 "generated daily from the GitHub API.", pal)
    b.rect(PAD, PAD, CARD_W, h - 2 * PAD, pal["card"], 14, pal["stroke"])
    b.rect(PAD + 16, PAD + 20, 2, 32, pal["gold"], 0)
    b.eyebrow(TEXT_X, PAD + 26, "GENERATED DAILY FROM THE GITHUB API")
    b.text(TEXT_X, PAD + 48, "The record, read straight from GitHub", "Fraunces", 16,
           pal["ink"], 600, -0.2)
    x = TEXT_X
    y = PAD + 60
    for label in ["STATS", "STREAK", "HEATMAP", "SNAKE", "LANGUAGES"]:
        x += b.chip(x, y, label, 22, 8.5, 10) + 7
    return b



# ================================================================ TOOLBOX
# the badge rows and their groups, taken from the toolbox table the README carried
# before the designed block replaced it. edit here, not in README.md.
TOOLBOX = [
    ('LANGUAGES', [
        'https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white',
        'https://img.shields.io/badge/SQL-4479A1?style=flat-square',
        'https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white',
        'https://img.shields.io/badge/JavaScript-F7DF1E?style=flat-square&logo=javascript&logoColor=black',
    ]),
    ('ML & DL', [
        'https://img.shields.io/badge/PyTorch-EE4C2C?style=flat-square&logo=pytorch&logoColor=white',
        'https://img.shields.io/badge/TensorFlow-FF6F00?style=flat-square&logo=tensorflow&logoColor=white',
        'https://img.shields.io/badge/Keras-D00000?style=flat-square&logo=keras&logoColor=white',
        'https://img.shields.io/badge/scikit--learn-F7931E?style=flat-square&logo=scikitlearn&logoColor=white',
        'https://img.shields.io/badge/XGBoost-006ACC?style=flat-square&logo=xgboost&logoColor=white',
    ]),
    ('NLP & LLM', [
        'https://img.shields.io/badge/Hugging%20Face-FFD21E?style=flat-square&logo=huggingface&logoColor=black',
        'https://img.shields.io/badge/LangChain-2E5E5B?style=flat-square&logo=langchain&logoColor=white',
        'https://img.shields.io/badge/LangGraph-2E5E5B?style=flat-square&logo=langgraph&logoColor=white',
        'https://img.shields.io/badge/spaCy-09A3D5?style=flat-square&logo=spacy&logoColor=white',
        'https://img.shields.io/badge/NLTK-154F5B?style=flat-square',
        'https://img.shields.io/badge/Gensim-2E86AB?style=flat-square',
        'https://img.shields.io/badge/Ollama-4A4A4A?style=flat-square&logo=ollama&logoColor=white',
        'https://img.shields.io/badge/llama.cpp-5C5C5C?style=flat-square',
        'https://img.shields.io/badge/sentence--transformers-7C3AED?style=flat-square',
        'https://img.shields.io/badge/QLoRA-6E4AFF?style=flat-square',
        'https://img.shields.io/badge/RAG-0B7285?style=flat-square',
        'https://img.shields.io/badge/Gemini-8E75B2?style=flat-square&logo=googlegemini&logoColor=white',
        'https://img.shields.io/badge/Groq-F55036?style=flat-square&logo=groq&logoColor=white',
        'https://img.shields.io/badge/ALLaM--7B-0B5FA5?style=flat-square',
        'https://img.shields.io/badge/Prompt%20Engineering-8B5CF6?style=flat-square',
        'https://img.shields.io/badge/Arabic%20NLP-0F766E?style=flat-square',
    ]),
    ('CV & RL', [
        'https://img.shields.io/badge/YOLOv8-111F68?style=flat-square&logo=ultralytics&logoColor=white',
        'https://img.shields.io/badge/OpenCV-5C3EE8?style=flat-square&logo=opencv&logoColor=white',
        'https://img.shields.io/badge/Stable--Baselines3-FF9E0F?style=flat-square',
        'https://img.shields.io/badge/Gymnasium-0081A5?style=flat-square',
        'https://img.shields.io/badge/Tesseract-5E5E5E?style=flat-square',
    ]),
    ('APPS & INFRA', [
        'https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white',
        'https://img.shields.io/badge/Streamlit-FF4B4B?style=flat-square&logo=streamlit&logoColor=white',
        'https://img.shields.io/badge/Gradio-F97316?style=flat-square&logo=gradio&logoColor=white',
        'https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white',
        'https://img.shields.io/badge/GitHub%20Actions-2088FF?style=flat-square&logo=githubactions&logoColor=white',
        'https://img.shields.io/badge/AWS-232F3E?style=flat-square&logo=amazonwebservices&logoColor=white',
        'https://img.shields.io/badge/Cloudflare%20Workers-F38020?style=flat-square&logo=cloudflareworkers&logoColor=white',
        'https://img.shields.io/badge/Node.js-5FA04E?style=flat-square&logo=nodedotjs&logoColor=white',
        'https://img.shields.io/badge/Git-F05032?style=flat-square&logo=git&logoColor=white',
        'https://img.shields.io/badge/Linux-FCC624?style=flat-square&logo=linux&logoColor=black',
    ]),
    ('DATA', [
        'https://img.shields.io/badge/pandas-150458?style=flat-square&logo=pandas&logoColor=white',
        'https://img.shields.io/badge/NumPy-013243?style=flat-square&logo=numpy&logoColor=white',
        'https://img.shields.io/badge/DuckDB-FFF000?style=flat-square&logo=duckdb&logoColor=black',
        'https://img.shields.io/badge/SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white',
        'https://img.shields.io/badge/MySQL-4479A1?style=flat-square&logo=mysql&logoColor=white',
        'https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white',
        'https://img.shields.io/badge/ChromaDB-FF6B35?style=flat-square',
    ]),
]

BADGE_DIR = Path(tempfile.gettempdir()) / "readme-block-badges"   # shield svgs, fetched once


def badge(url):
    """the badge svg for a shields.io url, downloaded once into the cache"""
    key = hashlib.sha1(url.encode()).hexdigest()[:16]
    path = BADGE_DIR / f"{key}.svg"
    if not path.exists():
        BADGE_DIR.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "readme-blocks"})
        path.write_bytes(urllib.request.urlopen(req, timeout=30).read())
    head = path.read_text(encoding="utf-8", errors="replace")[:500]
    w = float(re.search(r'width="([\d.]+)"', head).group(1))
    h = float(re.search(r'height="([\d.]+)"', head).group(1))
    return path, w, h

BADGE_H = 20
BADGE_GAP = 7
LABEL_X = PAD + 18
BADGE_X = PAD + 132
BADGE_RIGHT = W - PAD - 18


def toolbox(pal):
    rows = []
    y = PAD + 14
    for group, urls in TOOLBOX:
        placed, x = [], BADGE_X
        for u in urls:
            path, bw, bh = badge(u)
            if x + bw > BADGE_RIGHT and x > BADGE_X:
                placed.append((None, None))
                x = BADGE_X
            placed.append((x, u))
            x += bw + BADGE_GAP
        n_lines = 1 + sum(1 for x, _u in placed if x is None)
        h = n_lines * BADGE_H + (n_lines - 1) * 10 + 26
        rows.append((y, h, group, placed))
        y += h + 2
    height = y + PAD - 6
    total = sum(len(u) for _g, u in TOOLBOX)
    b = Block(height, f"Toolbox: {total} tools across languages, ML and DL, NLP and LLM, CV and RL, "
                      "apps and infra, and data.", pal)
    b.rect(PAD, PAD, CARD_W, height - 2 * PAD, pal["card"], 14, pal["stroke"])
    for i, (y, h, group, placed) in enumerate(rows):
        if i:
            b.line(PAD + 18, y, PAD + CARD_W - 18, y, pal["hair"], 1)
        b.eyebrow(LABEL_X, y + 20, group)
        by = y + 8
        for x, u in placed:
            if x is None:
                by += BADGE_H + 10
                continue
            path, bw, bh = badge(u)
            b.image(x, by, "data:image/svg+xml;base64," + base64.b64encode(
                Path(path).read_bytes()).decode(), bw, BADGE_H,
                u.split("badge/")[1].split("-")[0].replace("%20", " "))
    return b


# ================================================================ CONNECT
LINKS = [
    ("GITHUB", "elsayedelmandoh", "Repositories and the daily commits"),
    ("LINKEDIN", "elsayed-elmandoh", "The full professional record"),
    ("EMAIL", "elsayedelmandoh7@gmail.com", "The fastest way to reach him"),
    ("X", "aangparker", "Notes on what he is building"),
    ("HUGGING FACE", "elsayedelmandoh", "Spaces and live demos"),
    ("KAGGLE", "elsayedelmandoh", "Datasets and notebooks"),
    ("HACKERRANK", "elsayedelmandoh7", "Problem solving"),
    ("LEETCODE", "elsayedelmandoh7", "Problem solving"),
    ("SPOTIFY", "elsayedelmandoh", "What plays while he works"),
]


def connect(pal):
    cols = 3
    cw = (CARD_W - 2 * 11) / cols
    ch = 96
    rows = (len(LINKS) + cols - 1) // cols
    height = PAD + rows * ch + (rows - 1) * 11 + PAD
    b = Block(height, "Nine ways to reach Elsayed: GitHub, LinkedIn, email, X, Hugging Face, Kaggle, "
                      "HackerRank, LeetCode and Spotify.", pal)
    for i, (label, handle, note) in enumerate(LINKS):
        r, c = divmod(i, cols)
        x = PAD + c * (cw + 11)
        y = PAD + r * (ch + 11)
        b.rect(x, y, cw, ch, pal["card"], 14, pal["stroke"])
        b.eyebrow(x + 16, y + 24, label)
        hs = 13 if tw(handle, "Fraunces", 13, 600) <= cw - 32 else 11
        b.text(x + 16, y + 50, handle, "Fraunces", hs, pal["ink"], 600, -0.2, maxw=cw - 32)
        b.text(x + 16, y + 72, note, "IBM Plex Sans", 10.5, pal["body"], maxw=cw - 32)
    return b


# ================================================================ FOOTER
def footer(pal):
    h = 172
    b = Block(h, "Disappear. Grow. Until you become the connection you once wished you had..", pal)
    b.rect(PAD, PAD, CARD_W, h - 2 * PAD, pal["card"], 14, pal["stroke"])
    b.line(W / 2 - 40, PAD + 24, W / 2 + 40, PAD + 24, pal["gold"], 1.5)
    b.text(W / 2, PAD + 60, "Disappear. Grow. Until you become", "Fraunces", 20, pal["ink"], 600,
           -0.2, "middle")
    b.text(W / 2, PAD + 86, "the connection you once wished you had..", "Fraunces", 20, pal["ink"], 600,
           -0.2, "middle")
    b.text(W / 2, PAD + 108, "ELSAYED ELMANDOH · AI ENGINEER", "IBM Plex Mono", 8.5, pal["muted"],
           500, 2.0, "middle")
    return b


def main():
    for suffix, pal in (("dark", DARK), ("light", LIGHT)):
        save(f"readme-projects-{suffix}.svg", projects(pal))
        save(f"readme-opensource-{suffix}.svg", opensource(pal))
        save(f"readme-github-{suffix}.svg", github(pal))
        save(f"readme-toolbox-{suffix}.svg", toolbox(pal))
        save(f"readme-connect-{suffix}.svg", connect(pal))
        save(f"readme-footer-{suffix}.svg", footer(pal))
    print("blocks written")


if __name__ == "__main__":
    main()
