"""writes the designed readme section blocks into assets/ (stdlib + PIL for measuring only).

one block per section, 880 wide, dark and light variants, same tokens as
readme-hero / readme-about / readme-projects: Fraunces + IBM Plex, green #00FF00 (dark) / #0A6B0A (light),
card borders rgba(244,239,228,.12), rx 22 frame, rx 14 cards.

the fonts are the exact @font-face blobs already embedded in readme-hero-dark.svg,
so every block carries the same type as the approved ones.

the badge svgs are fetched from shields.io once and cached in a temp dir.

needs Pillow for text measurement: pip install Pillow

usage: python3 src/tools/build_readme_blocks.py   # writes the 12 blocks the README uses
"""

import base64
import hashlib
import html
import io
import re
import tempfile
import textwrap
import urllib.request
from pathlib import Path

from PIL import ImageFont
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[2]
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
    ink="#F4EFE4", muted="#9A9282", body="#CFC7B6", gold="#00FF00",
    link="#00FF00", chip="rgba(244,239,228,0.28)", hair="rgba(244,239,228,0.10)",
)
LIGHT = dict(
    page="#F7F2E6", card="#FCF9F1", stroke="rgba(22,33,31,0.16)",
    ink="#16211F", muted="#6C7A75", body="#3B4A46", gold="#0A6B0A",
    link="#0A6B0A", chip="rgba(22,33,31,0.28)", hair="rgba(22,33,31,0.12)",
)


class Block:
    def __init__(self, height, label, pal, frame=True):
        self.W = W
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
        lim = getattr(self, "W", W)
        lo = {"start": x, "middle": x - wd / 2, "end": x - wd}[anchor]
        assert lo >= 2 and lo + wd <= lim - 2, f"overflow {lim}px: {t!r} ({lo:.0f}..{lo + wd:.0f})"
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

    def mark(self, x, y, d, size, color, vb=None, extra=None):
        """one brand path, scaled into a size-square box and filled with a palette colour.
        vb is the source viewBox (x, y, w, h); brand icons are not all drawn on 24x24."""
        vx, vy, vw, vh = vb or (0.0, 0.0, 24.0, 24.0)
        sc = size / max(vw, vh)
        ox = x + (size - vw * sc) / 2
        oy = y + (size - vh * sc) / 2
        paths = f'<path fill="{color}" d="{d}"/>'
        for ed, rule in (extra or ()):
            paths += f'<path fill="{color}" fill-rule="{rule}" d="{ed}"/>'
        self.parts.append(
            f'<g transform="translate({ox:.2f} {oy:.2f}) scale({sc:.6f}) '
            f'translate({-vx:g} {-vy:g})">{paths}</g>'
        )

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


# ================================================================ PIECES
# An SVG shown through <img> on GitHub cannot carry a link, so every card that links
# somewhere is its own image, wrapped in <a> in the README. readme_html() prints the
# markup those files need, so the README never has to be hand-assembled.

GUT = 6            # transparent gutter baked round each card, so a grid spaces itself


class Piece(Block):
    """one card or chip: no page frame, its own size, its own subset of glyphs."""

    def __init__(self, w, h, label, pal):
        self.W = w
        self.h = h
        self.label = label
        self.p = pal
        self.parts = []

    def render(self):
        return (
            "<?xml version='1.0' encoding='UTF-8'?>\n"
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.W:g}" height="{self.h:g}" '
            f'viewBox="0 0 {self.W:g} {self.h:g}" role="img" aria-label="{esc_attr(self.label)}">\n'
            f"<title>{esc_text(self.label)}</title>\n<style>\n{FACES}\n</style>\n"
            + "\n".join(self.parts)
            + "\n</svg>\n"
        )


_SUBSET_CACHE = {}


def _subset(b64, chars):
    """the same face, cut down to the glyphs one file draws."""
    key = (hashlib.sha1(b64.encode()).hexdigest(), "".join(sorted(chars)))
    if key in _SUBSET_CACHE:
        return _SUBSET_CACHE[key]
    font = TTFont(io.BytesIO(base64.b64decode(b64)))
    opt = Options()
    opt.layout_features = []          # no kerning/ligature tables: they are most of a small file
    opt.hinting = False
    opt.desubroutinize = True
    opt.name_IDs = ["*"]
    opt.name_legacy = True
    opt.notdef_outline = True
    opt.drop_tables += ["GSUB", "GPOS", "GDEF", "MATH", "BASE", "DSIG", "VORG", "EBDT", "EBLC",
                        "EBSC", "SVG ", "PCLT", "VDMX", "hdmx", "LTSH", "gasp"]
    sub = Subsetter(options=opt)
    sub.populate(unicodes=[ord(c) for c in chars])
    sub.subset(font)
    buf = io.BytesIO()
    font.save(buf)
    out = base64.b64encode(buf.getvalue()).decode()
    _SUBSET_CACHE[key] = out
    return out


def shrink(svg):
    chars = set("".join(re.findall(r">([^<>]*)</text>", svg))) | {" "}
    faces = "\n".join(
        f"@font-face{{font-family:'{fam}';font-style:normal;font-weight:{wt};"
        f"src:url(data:font/ttf;base64,{_subset(b64, chars)}) format('truetype');}}"
        for (fam, wt), b64 in _BLOBS.items()
    )
    return re.sub(r"<style>\n.*?\n</style>", "<style>\n" + faces + "\n</style>", svg, flags=re.S)


def save_piece(name, piece):
    (ASSETS / name).write_text(shrink(piece.render()), encoding="utf-8")
    return name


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
    # figures from the repo README at HEAD (Overview: SGD champion, Acc 0.8903, F1 0.8902) and its
    # ten saved model artifacts, SGD among nine others, over 80,000 training / 20,000 held-out reviews
    ("TEXT CLASSIFICATION", "csai801-sentiment-sleuth",
     "Ten classical classifiers on TF-IDF n-grams over 80,000 Amazon reviews, tuned and compared "
     "against each other, with a live demo that puts them side by side.",
     "SGD champion at 0.8903 accuracy and 0.8902 F1 on 20,000 held-out reviews, ahead of nine other "
     "classical models"),
]

PROJ_W, PROJ_H = 409.5, 219
DESC_W = 377
RESULT_W = 365


def project_card(pal, i, item):
    eyebrow, title, desc, result = item
    w, h = PROJ_W + 2 * GUT, PROJ_H + 2 * GUT
    label = f"{title}: {result}" if result else f"{title}: {desc.split('.')[0]}."
    b = Piece(w, h, label, pal)
    x, y = GUT, GUT
    b.rect(x, y, PROJ_W, PROJ_H, pal["card"], 14, pal["stroke"])
    b.text(x + 16, y + 28, f"{i + 1:02d} · {eyebrow}", "IBM Plex Mono", 9, pal["muted"], 500, 1.7)
    b.text(x + 16, y + 56, title, "Fraunces", 18, pal["ink"], 600, -0.2)
    ty = y + 80
    for ln in wrap(desc, "IBM Plex Sans", 12, DESC_W):
        b.text(x + 16, ty, ln, "IBM Plex Sans", 12, pal["body"])
        ty += 16
    rlines = wrap(result, "IBM Plex Sans", 12, RESULT_W) if result else []
    by = ty - 16 + 20
    link_y = by + 28 + 15 * (len(rlines) - 1) + 29 if rlines else y + PROJ_H - 22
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
    ("openhalal", "#107", "16 DEC 2026",
     "Arabic labels write mono- and diglycerides three ways, and only the adjective-first form "
     "was caught. All three now raise E471, and a label that says the emulsifier is plant keeps "
     "its clean verdict."),
    ("ofinTech-Desk", "#140", "13 DEC 2026",
     "Arabic is folded once before the search runs, so a word is found however it was written. "
     "508 lines added, 13 removed across 8 files."),
    ("openhalal", "#64", "13 DEC 2026",
     "An Arabic negation exception, so \"contains no pork\" and \"alcohol-free\" stop raising alarms. "
     "Credited in the project's README and changelog."),
    ("shamy-arabic-nlp", "#476", "13 DEC 2026",
     "Six more everyday words the letter rules got wrong."),
    ("shamy-arqam", "#8", "13 DEC 2026",
     "find_digits() returns every digit in a string with its position and digit system, and "
     "digit_style() is rebuilt on top of it."),
    ("shamy-arabic-nlp", "#474", "13 DEC 2026",
     "Six everyday Egyptian words now spell from the lexicon instead of the letter rules."),
]


PR_CARD_W = PROJ_W          # the same card as the project grid: one width, one rhythm
PR_CARD_H = PROJ_H
PR_WIDE_W = 2 * PR_CARD_W + 2 * GUT   # a full-width row, so it spans both columns exactly


def pr_card(pal, i, repo, pr, date, desc, wide=False):
    """one pull request, in the same card language as the project grid.
    The PR reference is the card's meta: a gold rule, a label, then #num and the date."""
    cw = PR_WIDE_W if wide else PR_CARD_W
    ch = PR_CARD_H
    b = Piece(cw + 2 * GUT, ch + 2 * GUT, f"{repo} {pr}: {desc}", pal)
    x, y = GUT, GUT
    b.rect(x, y, cw, ch, pal["card"], 14, pal["stroke"])
    owner = PR_URLS[(repo, pr)].split("/")[0]
    b.text(x + 16, y + 28, f"{i + 1:02d} · {owner.upper()}", "IBM Plex Mono", 9, pal["muted"],
           500, 1.7)
    b.text(x + 16, y + 56, repo, "Fraunces", 18, pal["ink"], 600, -0.2)
    dw = 620 if wide else DESC_W
    ty = y + 80
    for ln in wrap(desc, "IBM Plex Sans", 12, dw):
        b.text(x + 16, ty, ln, "IBM Plex Sans", 12, pal["body"])
        ty += 16
    # the meta sits on the card's baseline, not under the description, so the five
    # cards line up across the grid however their descriptions wrap
    by = y + ch - 84
    b.rect(x + 16, by, 2, 15 * 2 + 8, pal["gold"], 0)
    b.text(x + 28, by + 10, "PULL REQUEST", "IBM Plex Mono", 8.5, pal["gold"], 500, 1.8)
    b.text(x + 28, by + 28, f"{pr} · {date}", "IBM Plex Mono", 11, pal["ink"], 500, 0.6)
    b.text(x + 16, y + ch - 22, "github.com/" + pr_url(repo, pr), "IBM Plex Mono", 9,
           pal["link"], 500, 0.2)
    return b


# ================================================================ CONNECT
LINKS = [
    ("GITHUB", "elsayedelmandoh", "Repositories and the daily commits",
     "https://github.com/elsayedelmandoh"),
    ("LINKEDIN", "elsayed-elmandoh", "The full professional record",
     "https://www.linkedin.com/in/elsayed-elmandoh-b5849a1b8/"),
    ("EMAIL", "elsayedelmandoh7@gmail.com", "The fastest way to reach him",
     "mailto:elsayedelmandoh7@gmail.com"),
    ("X", "aangparker", "Notes on what he is building", "https://x.com/aangparker"),
    ("HUGGING FACE", "elsayedelmandoh", "Spaces and live demos",
     "https://huggingface.co/elsayedelmandoh"),
    ("KAGGLE", "elsayedelmandoh", "Datasets and notebooks",
     "https://www.kaggle.com/elsayedelmandoh"),
    ("HACKERRANK", "elsayedelmandoh7", "Problem solving",
     "https://www.hackerrank.com/profile/elsayedelmandoh7"),
    ("LEETCODE", "elsayedelmandoh7", "Problem solving",
     "https://leetcode.com/u/elsayedelmandoh7/"),
    ("DEEP-ML", "u4AHY6TYheUTK9Xx8jjklFerg533", "Daily machine learning problems",
     "https://www.deep-ml.com/profile/u4AHY6TYheUTK9Xx8jjklFerg533"),
    ("SPOTIFY", "elsayedelmandoh", "What plays while he works",
     "https://open.spotify.com/user/t8vsvtmgjc583xv7d6dyxh2rb"),
]

MARK = 16          # brand mark inside a badge
BADGE_H = 34
BADGE_PAD_L, BADGE_GAP, BADGE_PAD_R = 12, 8, 14


def account_badge(pal, label):
    """one account as a pill: the mark, then its name. The name is the platform, not the
    handle - nine handles of "elsayedelmandoh" side by side say nothing the mark does not."""
    lw = tw(label, "IBM Plex Mono", 9, 500, 1.6)
    bw = BADGE_PAD_L + MARK + BADGE_GAP + lw + BADGE_PAD_R
    b = Piece(bw + 8, BADGE_H + 8, f"{label}", pal)
    b.rect(4, 4, bw, BADGE_H, "none", BADGE_H / 2, pal["chip"], 1)
    if label in LOGOS:
        entry = LOGOS[label]
        d, vb = entry[0], entry[1]
        extra = entry[2] if len(entry) > 2 else None
        b.mark(4 + BADGE_PAD_L, 4 + (BADGE_H - MARK) / 2, d, MARK, pal["gold"], vb, extra)
    b.text(4 + BADGE_PAD_L + MARK + BADGE_GAP, 4 + BADGE_H / 2 + 3.2, label, "IBM Plex Mono", 9,
           pal["ink"], 500, 1.6)
    return b


# ================================================================ CHIPS
# (slug, label, url) - the two links that sit under the account badges.
MORE_CHIPS = [
    ("portfolio", "PORTFOLIO", "https://elsayedelmandoh.github.io/"),
    ("repositories", "ALL REPOSITORIES",
     "https://github.com/elsayedelmandoh/elsayedelmandoh/blob/main/docs/repos.md"),
]


def chip(pal, label):
    cwid = tw(label, "IBM Plex Mono", 8.5, 500, 1.4) + 28
    b = Piece(cwid + 8, 28 + 8, label, pal)
    b.chip(4, 4, label, 28, 8.5, 14)
    return b


# ================================================================ README MARKUP
def picture(src_dark, src_light, alt, width=None):
    w = f' width="{width}"' if width else ""
    txt = html.escape(alt[0], quote=True)
    return (f'<a href="{alt[1]}"><picture>'
            f'<source media="(prefers-color-scheme: dark)" srcset="{src_dark}">'
            f'<img{w} alt="{txt}" src="{src_light}"></picture></a>')


def readme_html():
    """the markup the pieces need; the README carries this, generated from the data above."""
    out = []

    out.append("<p align=\"center\">")
    rows = [PROJECTS[i:i + 2] for i in range(0, len(PROJECTS), 2)]
    for r, row in enumerate(rows):
        if r:
            out.append("</p>\n\n<p align=\"center\">")
        out.append("".join(
            picture(f"assets/card-{p[1]}-dark.svg", f"assets/card-{p[1]}-light.svg",
                    (f"{p[1]}: {p[3]}" if p[3] else f"{p[1]}: {p[2].split('.')[0]}",
                     f"https://github.com/elsayedelmandoh/{p[1]}"),
                    "48%")
            for p in row))
    out.append("</p>")
    projects = "\n".join(out)

    out = ["<p align=\"center\">"]
    rows = [PRS[i:i + 2] for i in range(0, len(PRS), 2)]
    for k, row in enumerate(rows):
        if k:
            out.append("</p>\n\n<p align=\"center\">")
        wide = len(row) == 1
        out.append("".join(
            picture(f"assets/pr-{slugify(r)}-{pr.lstrip('#')}-dark.svg",
                    f"assets/pr-{slugify(r)}-{pr.lstrip('#')}-light.svg",
                    (f"{r} {pr}: {d}", f"https://github.com/{pr_url(r, pr)}"),
                    "96%" if wide else "48%")
            for r, pr, _dt, d in row))
    out.append("</p>")
    opensource = "\n".join(out)

    out = ["<p align=\"center\">"]
    rows = [LINKS[:5], LINKS[5:]]
    for r, row in enumerate(rows):
        if r:
            out.append("</p>\n\n<p align=\"center\">")
        out.append(" ".join(
            picture(f"assets/badge-{slugify(l[0])}-dark.svg", f"assets/badge-{slugify(l[0])}-light.svg",
                    (f"{l[0]}: {l[2]}", l[3]))
            for l in row))
    out.append("</p>")
    out.append("")
    out.append("<p align=\"center\">")
    out.append(" ".join(
        picture(f"assets/chip-{slug}-dark.svg", f"assets/chip-{slug}-light.svg", (label, url))
        for slug, label, url in MORE_CHIPS))
    out.append("</p>")
    connect = "\n".join(out)

    return projects, opensource, connect


def slugify(t):
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")


PR_URLS = {
    ("openhalal", "#107"): "sTUNTOW/openhalal/pull/107",
    ("shamy-arabic-nlp", "#474"): "omarelshamy25x/shamy-arabic-nlp/pull/474",
    ("shamy-arabic-nlp", "#476"): "omarelshamy25x/shamy-arabic-nlp/pull/476",
    ("shamy-arqam", "#8"): "omarelshamy25x/shamy-arqam/pull/8",
    ("openhalal", "#64"): "sTUNTOW/openhalal/pull/64",
    ("ofinTech-Desk", "#140"): "OfinTech/ofinTech-Desk/pull/140",
}


def pr_url(repo, pr):
    return PR_URLS[(repo, pr)]




# ================================================================ LOGOS
# 24x24 path data, inline because the block renders as an <img> on GitHub and fetches nothing.
# source: Simple Icons (CC0 path data), simple-icons/simple-icons@bdb4f106 icons/<slug>.svg,
# except LinkedIn, which current Simple Icons no longer ships: that path is from tag v13.0.0.
# brand marks: inline path data, because this block renders as an <img> on GitHub and fetches
# nothing. Simple Icons (CC0), simple-icons/simple-icons@bdb4f106 icons/<slug>.svg, except:
#   LINKEDIN - current Simple Icons no longer ships it; path from tag v13.0.0.
#   KAGGLE   - Simple Icons only has the wordmark, illegible at this size; the K mark is
#              Font Awesome Free 6.7.2 (CC BY 4.0, fontawesome.com/license/free).
LOGOS = {
    # Deep-ML: its own icon.svg (deep-ml.com/icon.svg), the pixel M-L and the small blue
    # spark it sits beside. Two paths, because the spark needs the other fill rule.
    "DEEP-ML": ("M36.4 365.4C31.4 363.0 30.0 359.4 30.0 349.2C30.0 344.2 29.7 339.5 29.4 338.6C28.9 337.3 27.1 337.0 19.9 337.0C9.3 337.0 4.9 335.5 2.0 330.8C0.0 327.5 0.0 326.2 0.0 183.5C0.0 70.3 0.3 39.0 1.3 37.0C2.0 35.7 4.1 33.5 5.9 32.3C8.9 30.3 10.6 30.0 18.9 30.0C25.1 30.0 29.0 29.6 29.8 28.8C30.5 28.1 31.0 24.4 31.0 19.3C31.0 9.8 32.4 5.4 36.5 2.2C39.3 0.0 39.3 -0.0 95.2 0.0C156.5 0.0 155.3 -0.1 158.5 6.0C159.5 8.0 160.0 11.8 160.0 18.3C160.0 24.2 160.4 28.0 161.2 28.8C162.0 29.6 166.0 30.0 172.4 30.0C183.8 30.0 186.4 30.9 189.7 35.9C191.7 38.9 192.0 40.5 192.0 50.1C192.0 63.2 191.8 63.0 205.3 63.0C213.3 63.0 215.1 63.3 217.4 65.1C221.7 68.5 222.5 70.9 223.0 83.5L223.5 95.5L233.3 96.1C248.4 97.0 252.0 100.8 252.0 116.1C252.0 123.1 252.3 124.9 253.6 125.4C254.5 125.7 259.4 126.0 264.6 126.0C273.5 126.0 274.1 126.1 277.2 128.9L280.5 131.8L281.0 152.3C281.4 167.5 281.8 173.1 282.9 174.4C284.1 175.8 287.0 176.0 306.1 176.0C327.5 176.0 327.9 176.0 329.4 173.8C330.7 172.0 331.0 168.2 331.0 153.7C331.0 133.9 331.7 130.8 336.9 127.7C339.0 126.5 342.1 126.0 348.3 126.0C353.0 126.0 357.5 125.7 358.4 125.4C359.7 124.9 360.0 123.1 360.0 116.1C360.0 100.8 363.6 97.0 378.7 96.1L388.4 95.5L389.2 92.0C389.6 90.1 389.9 84.6 389.9 79.9C389.8 70.2 390.7 67.8 395.3 65.0C397.8 63.4 400.3 63.0 407.1 63.0C413.1 63.0 416.1 62.6 416.9 61.7C417.5 60.9 418.2 55.0 418.6 48.4C418.9 41.9 419.6 35.5 420.2 34.3C422.3 29.9 425.9 28.6 436.5 28.0L446.5 27.5L447.0 17.5C447.6 6.7 448.9 3.3 453.6 1.2C455.2 0.4 463.0 0.0 475.6 0.0C502.1 0.0 503.1 0.6 504.0 16.5L504.5 25.5L514.0 26.0C524.3 26.6 527.0 27.6 529.8 31.7C531.4 34.2 531.5 42.5 532.0 159.0L532.5 283.5L573.0 284.0C603.4 284.4 614.1 284.8 615.8 285.8C620.1 288.3 621.5 291.8 622.0 302.0L622.5 311.5L633.0 312.0C651.1 312.9 652.3 314.8 651.8 340.9C651.5 360.7 651.1 361.8 644.4 365.0C640.4 367.0 638.4 367.0 568.6 366.8L496.8 366.5L493.4 362.8C490.1 359.1 490.0 358.8 490.0 350.7C490.0 345.6 489.5 341.9 488.8 341.2C488.1 340.5 484.4 340.0 479.3 340.0C469.4 340.0 466.0 338.6 463.6 333.6C462.2 330.5 462.0 320.2 462.0 223.6C462.0 119.3 462.0 117.0 460.1 116.0C457.6 114.7 442.4 114.7 439.9 116.0C438.2 117.0 438.0 118.2 438.0 130.6C438.0 146.0 436.9 149.8 431.8 153.0C429.2 154.6 426.8 155.0 419.7 155.0C406.6 155.0 407.0 154.5 407.0 170.3C407.0 190.8 404.3 194.0 387.3 194.0C379.2 194.0 377.9 194.2 377.0 195.9C376.5 197.0 376.0 203.8 376.0 211.0L376.0 224.2L372.6 227.6L369.2 231.0L358.8 231.0C352.0 231.0 347.8 231.4 346.8 232.2C345.5 233.3 345.1 236.0 344.8 246.5C344.3 267.8 343.9 268.0 310.5 268.0C277.3 268.0 276.9 267.8 276.2 246.0C275.9 236.1 275.5 233.2 274.2 232.2C273.2 231.5 269.3 231.0 263.7 231.0C255.0 231.0 254.7 230.9 251.6 227.8C248.4 224.6 248.3 224.2 247.6 213.1C247.3 206.8 246.7 201.3 246.4 200.9C246.1 200.4 241.7 200.0 236.7 200.0C220.8 200.0 218.0 196.6 218.0 177.2C218.0 169.4 217.6 165.0 216.8 164.2C216.0 163.4 212.3 163.0 206.8 163.0C191.6 163.0 188.5 159.8 188.7 143.8C188.9 131.1 188.8 131.0 176.3 131.0C160.9 131.0 158.0 127.7 158.0 110.5C158.0 98.9 158.1 99.0 143.5 99.0L132.8 99.0L129.4 95.6L126.0 92.2L126.0 81.0C126.0 74.9 125.5 69.0 125.0 67.9C124.0 66.1 122.6 66.0 94.9 66.0L66.0 66.0L65.0 68.6C64.4 70.2 64.0 113.2 64.0 184.3C64.0 285.2 64.2 297.8 65.6 299.8C67.0 301.9 67.8 302.0 80.1 302.0C87.3 302.0 94.0 301.6 95.0 301.0C96.5 300.2 96.9 298.2 97.5 288.8C97.9 282.6 98.7 276.7 99.2 275.7C101.2 271.8 106.1 270.0 114.7 270.0C122.0 270.0 123.1 269.8 124.4 267.8C125.8 265.8 126.0 258.8 126.0 211.2L126.0 156.8L128.9 153.9L131.8 151.0L148.7 151.0C164.5 151.0 165.8 151.1 167.9 153.1C171.1 156.1 172.0 159.2 172.0 167.5C172.0 175.8 172.2 176.0 180.0 176.0C186.7 176.0 189.5 179.4 190.3 188.2C191.3 200.5 191.1 291.8 190.1 295.8C189.5 297.9 187.9 300.7 186.4 302.1C184.2 304.2 182.7 304.5 175.7 304.8C162.1 305.3 163.0 304.6 163.0 315.3C163.0 331.1 159.4 335.2 144.7 336.0L135.5 336.5L135.0 347.2C134.4 359.2 133.1 362.1 126.9 365.2C123.8 366.8 119.5 367.0 81.5 367.0C46.1 367.0 39.0 366.7 36.4 365.4Z", (0.0, 0.0, 657.0, 367.0), [("M576.2 98.7C571.1 95.8 570.5 93.7 570.2 75.7C569.8 57.2 570.3 54.6 575.2 50.5C577.9 48.2 578.9 48.0 588.5 48.0C597.8 48.0 599.0 47.8 600.0 46.1C600.6 44.9 601.0 36.7 601.0 26.5C601.0 -0.3 600.6 0.0 629.7 0.0C657.4 0.0 657.0 -0.4 657.0 26.3C657.0 42.4 656.8 43.9 654.9 46.4C651.6 50.6 649.1 51.5 638.5 52.0L628.5 52.5L628.0 62.2C627.5 71.1 627.3 72.2 624.8 74.7C622.5 77.0 621.0 77.5 614.8 77.9L607.5 78.5L607.0 86.3C606.5 93.6 606.3 94.4 603.2 97.1C600.0 99.9 599.7 100.0 589.2 100.0C582.6 99.9 577.6 99.5 576.2 98.7Z", "nonzero")]),
    "GITHUB": ("M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12", None),
    "LINKEDIN": ("M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433c-1.144 0-2.063-.926-2.063-2.065 0-1.138.92-2.063 2.063-2.063 1.14 0 2.064.925 2.064 2.063 0 1.139-.925 2.065-2.064 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z", None),
    "EMAIL": ("M24 5.457v13.909c0 .904-.732 1.636-1.636 1.636h-3.819V11.73L12 16.64l-6.545-4.91v9.273H1.636A1.636 1.636 0 0 1 0 19.366V5.457c0-2.023 2.309-3.178 3.927-1.964L5.455 4.64 12 9.548l6.545-4.91 1.528-1.145C21.69 2.28 24 3.434 24 5.457z", None),
    "X": ("M14.234 10.162 22.977 0h-2.072l-7.591 8.824L7.251 0H.258l9.168 13.343L.258 24H2.33l8.016-9.318L16.749 24h6.993zm-2.837 3.299-.929-1.329L3.076 1.56h3.182l5.965 8.532.929 1.329 7.754 11.09h-3.182z", None),
    "HUGGING FACE": ("M12.025 1.13c-5.77 0-10.449 4.647-10.449 10.378 0 1.112.178 2.181.503 3.185.064-.222.203-.444.416-.577a.96.96 0 0 1 .524-.15c.293 0 .584.124.84.284.278.173.48.408.71.694.226.282.458.611.684.951v-.014c.017-.324.106-.622.264-.874s.403-.487.762-.543c.3-.047.596.06.787.203s.31.313.4.467c.15.257.212.468.233.542.01.026.653 1.552 1.657 2.54.616.605 1.01 1.223 1.082 1.912.055.537-.096 1.059-.38 1.572.637.121 1.294.187 1.967.187.657 0 1.298-.063 1.921-.178-.287-.517-.44-1.041-.384-1.581.07-.69.465-1.307 1.081-1.913 1.004-.987 1.647-2.513 1.657-2.539.021-.074.083-.285.233-.542.09-.154.208-.323.4-.467a1.08 1.08 0 0 1 .787-.203c.359.056.604.29.762.543s.247.55.265.874v.015c.225-.34.457-.67.683-.952.23-.286.432-.52.71-.694.257-.16.547-.284.84-.285a.97.97 0 0 1 .524.151c.228.143.373.388.43.625l.006.04a10.3 10.3 0 0 0 .534-3.273c0-5.731-4.678-10.378-10.449-10.378M8.327 6.583a1.5 1.5 0 0 1 .713.174 1.487 1.487 0 0 1 .617 2.013c-.183.343-.762-.214-1.102-.094-.38.134-.532.914-.917.71a1.487 1.487 0 0 1 .69-2.803m7.486 0a1.487 1.487 0 0 1 .689 2.803c-.385.204-.536-.576-.916-.71-.34-.12-.92.437-1.103.094a1.487 1.487 0 0 1 .617-2.013 1.5 1.5 0 0 1 .713-.174m-10.68 1.55a.96.96 0 1 1 0 1.921.96.96 0 0 1 0-1.92m13.838 0a.96.96 0 1 1 0 1.92.96.96 0 0 1 0-1.92M8.489 11.458c.588.01 1.965 1.157 3.572 1.164 1.607-.007 2.984-1.155 3.572-1.164.196-.003.305.12.305.454 0 .886-.424 2.328-1.563 3.202-.22-.756-1.396-1.366-1.63-1.32q-.011.001-.02.006l-.044.026-.01.008-.03.024q-.018.017-.035.036l-.032.04a1 1 0 0 0-.058.09l-.014.025q-.049.088-.11.19a1 1 0 0 1-.083.116 1.2 1.2 0 0 1-.173.18q-.035.029-.075.058a1.3 1.3 0 0 1-.251-.243 1 1 0 0 1-.076-.107c-.124-.193-.177-.363-.337-.444-.034-.016-.104-.008-.2.022q-.094.03-.216.087-.06.028-.125.063l-.13.074q-.067.04-.136.086a3 3 0 0 0-.135.096 3 3 0 0 0-.26.219 2 2 0 0 0-.12.121 2 2 0 0 0-.106.128l-.002.002a2 2 0 0 0-.09.132l-.001.001a1.2 1.2 0 0 0-.105.212q-.013.036-.024.073c-1.139-.875-1.563-2.317-1.563-3.203 0-.334.109-.457.305-.454m.836 10.354c.824-1.19.766-2.082-.365-3.194-1.13-1.112-1.789-2.738-1.789-2.738s-.246-.945-.806-.858-.97 1.499.202 2.362c1.173.864-.233 1.45-.685.64-.45-.812-1.683-2.896-2.322-3.295s-1.089-.175-.938.647 2.822 2.813 2.562 3.244-1.176-.506-1.176-.506-2.866-2.567-3.49-1.898.473 1.23 2.037 2.16c1.564.932 1.686 1.178 1.464 1.53s-3.675-2.511-4-1.297c-.323 1.214 3.524 1.567 3.287 2.405-.238.839-2.71-1.587-3.216-.642-.506.946 3.49 2.056 3.522 2.064 1.29.33 4.568 1.028 5.713-.624m5.349 0c-.824-1.19-.766-2.082.365-3.194 1.13-1.112 1.789-2.738 1.789-2.738s.246-.945.806-.858.97 1.499-.202 2.362c-1.173.864.233 1.45.685.64.451-.812 1.683-2.896 2.322-3.295s1.089-.175.938.647-2.822 2.813-2.562 3.244 1.176-.506 1.176-.506 2.866-2.567 3.49-1.898-.473 1.23-2.037 2.16c-1.564.932-1.686 1.178-1.464 1.53s3.675-2.511 4-1.297c.323 1.214-3.524 1.567-3.287 2.405.238.839 2.71-1.587 3.216-.642.506.946-3.49 2.056-3.522 2.064-1.29.33-4.568 1.028-5.713-.624", None),
    "KAGGLE": ("M304.2 501.5L158.4 320.3 298.2 185c2.6-2.7 1.7-10.5-5.3-10.5h-69.2c-3.5 0-7 1.8-10.5 5.3L80.9 313.5V7.5q0-7.5-7.5-7.5H21.5Q14 0 14 7.5v497q0 7.5 7.5 7.5h51.9q7.5 0 7.5-7.5v-109l30.8-29.3 110.5 140.6c3 3.5 6.5 5.3 10.5 5.3h66.9q5.25 0 6-3z", (0, 0, 320, 512)),
    "HACKERRANK": ("M0 0v24h24V0zm9.95 8.002h1.805c.061 0 .111.05.111.111v7.767c0 .061-.05.111-.11.111H9.95c-.061 0-.111-.05-.111-.11v-2.87H7.894v2.87c0 .06-.05.11-.11.11H5.976a.11.11 0 01-.11-.11V8.112c0-.06.05-.11.11-.11h1.806c.061 0 .11.05.11.11v2.869H9.84v-2.87c0-.06.05-.11.11-.11zm2.999 0h5.778c.061 0 .111.05.111.11v7.767a.11.11 0 01-.11.112h-5.78a.11.11 0 01-.11-.11V8.111c0-.06.05-.11.11-.11z", None),
    "LEETCODE": ("M13.483 0a1.374 1.374 0 0 0-.961.438L7.116 6.226l-3.854 4.126a5.266 5.266 0 0 0-1.209 2.104 5.35 5.35 0 0 0-.125.513 5.527 5.527 0 0 0 .062 2.362 5.83 5.83 0 0 0 .349 1.017 5.938 5.938 0 0 0 1.271 1.818l4.277 4.193.039.038c2.248 2.165 5.852 2.133 8.063-.074l2.396-2.392c.54-.54.54-1.414.003-1.955a1.378 1.378 0 0 0-1.951-.003l-2.396 2.392a3.021 3.021 0 0 1-4.205.038l-.02-.019-4.276-4.193c-.652-.64-.972-1.469-.948-2.263a2.68 2.68 0 0 1 .066-.523 2.545 2.545 0 0 1 .619-1.164L9.13 8.114c1.058-1.134 3.204-1.27 4.43-.278l3.501 2.831c.593.48 1.461.387 1.94-.207a1.384 1.384 0 0 0-.207-1.943l-3.5-2.831c-.8-.647-1.766-1.045-2.774-1.202l2.015-2.158A1.384 1.384 0 0 0 13.483 0zm-2.866 12.815a1.38 1.38 0 0 0-1.38 1.382 1.38 1.38 0 0 0 1.38 1.382H20.79a1.38 1.38 0 0 0 1.38-1.382 1.38 1.38 0 0 0-1.38-1.382z", None),
    "SPOTIFY": ("M12 0C5.4 0 0 5.4 0 12s5.4 12 12 12 12-5.4 12-12S18.66 0 12 0zm5.521 17.34c-.24.359-.66.48-1.021.24-2.82-1.74-6.36-2.101-10.561-1.141-.418.122-.779-.179-.899-.539-.12-.421.18-.78.54-.9 4.56-1.021 8.52-.6 11.64 1.32.42.18.479.659.301 1.02zm1.44-3.3c-.301.42-.841.6-1.262.3-3.239-1.98-8.159-2.58-11.939-1.38-.479.12-1.02-.12-1.14-.6-.12-.48.12-1.021.6-1.141C9.6 9.9 15 10.561 18.72 12.84c.361.181.54.78.241 1.2zm.12-3.36C15.24 8.4 8.82 8.16 5.16 9.301c-.6.179-1.2-.181-1.38-.721-.18-.601.18-1.2.72-1.381 4.26-1.26 11.28-1.02 15.721 1.621.539.3.719 1.02.419 1.56-.299.421-1.02.599-1.559.3z", None),
}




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



# ================================================================ MAIN
def main():
    for suffix, pal in (("dark", DARK), ("light", LIGHT)):
        for i, p in enumerate(PROJECTS):
            save_piece(f"card-{p[1]}-{suffix}.svg", project_card(pal, i, p))
        for i, (repo, pr, date, desc) in enumerate(PRS):
            save_piece(f"pr-{slugify(repo)}-{pr.lstrip('#')}-{suffix}.svg",
                       pr_card(pal, i, repo, pr, date, desc,
                               wide=(len(PRS) % 2 == 1 and i == len(PRS) - 1)))
        for label, _handle, _note, _url in LINKS:
            save_piece(f"badge-{slugify(label)}-{suffix}.svg", account_badge(pal, label))
        for slug, label, _url in MORE_CHIPS:
            save_piece(f"chip-{slug}-{suffix}.svg", chip(pal, label))
        save(f"readme-toolbox-{suffix}.svg", toolbox(pal))
        save(f"readme-footer-{suffix}.svg", footer(pal))
    print("blocks written")


if __name__ == "__main__":
    main()
