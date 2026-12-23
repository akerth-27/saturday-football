"""Put one week's data into the fixed page template.
    python build_dashboard.py [out/dashboard_data.json] [out]
Writes dashboard.html, index.html (the same page) and email_body.html. The template never changes from week to week."""
import base64, json, sys
from pathlib import Path
from pipeline.emailer import email

ROOT = Path(__file__).resolve().parent
EMBLEMS = {"nfl": "nfl_prime_time", "bengals": "bengals_stripes", "bears": "bears_midway", "cfb": "cfb_bowl_patch", "osu": "osu_buckeye"}
FONTS = (("Barlow", 400, "barlow-latin-400-normal.woff2"), ("Barlow", 600, "barlow-latin-600-normal.woff2"), ("Barlow Condensed", 600, "barlow-condensed-latin-600-normal.woff2"), ("Barlow Condensed", 700, "barlow-condensed-latin-700-normal.woff2"),
         ("Barlow Condensed", "800;font-style:italic", "barlow-condensed-latin-800-italic.woff2"), ("Graduate", 400, "graduate-latin-400-normal.woff2"))


def embed(o) -> str:
    """JSON that cannot close its own script tag. The page then writes every value as text, never as markup."""
    return json.dumps(o, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def emblems() -> str:
    """Our own artwork, written into the page. A tab whose file is missing shows its name tag instead."""
    return "".join(f'<template id="emblem-{k}">{f.read_text(encoding="utf-8").strip()}</template>' for k, n in EMBLEMS.items() if (f := ROOT / f"assets/logos/{n}.svg").exists())


def build(data: dict, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    faces = "".join(f"@font-face{{font-family:'{n}';font-weight:{w};font-display:swap;src:url(data:font/woff2;base64,{base64.b64encode((ROOT / 'templates/fonts' / f).read_bytes()).decode()}) format('woff2')}}" for n, w, f in FONTS)
    page = (ROOT / "templates/dashboard_template.html").read_text(encoding="utf-8").replace("/*FONTS*/", faces).replace("<!--EMBLEMS-->", emblems()).replace("/*DATA*/", embed(data))
    for n in ("dashboard.html", "index.html"):
        (out / n).write_text(page, encoding="utf-8")
    (out / "email_body.html").write_text(email(data), encoding="utf-8")


if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "out/dashboard_data.json"
    build(json.loads(src.read_text(encoding="utf-8")), Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "out")
