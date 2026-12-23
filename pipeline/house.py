"""Show every chosen pick at Adam's own sportsbook (config: my_book).

picks.py chooses, ranks and sizes every pick from all sportsbooks. This module runs afterwards and only changes the numbers on display:
the line, price, edge and parlay payout become the ones at my_book. What the choice was based on stays in `basis`.
When my_book has no line for a pick, the pick says so and names the book its number comes from."""
from __future__ import annotations
import math
from .common import decimal, fmt_odds, parlay
from .picks import sgp_note, tag_edge

BASIS = ("pick_label", "line", "book", "point", "price", "ml_price", "model_edge_pct", "win_prob", "confidence", "tags", "combined")
EDGE_TAGS = ("Qualitative Lean", "Low-Edge Lean")


def pct(e) -> str:
    return "N/A" if e is None or e == "N/A" else f"{round(e, 1) + 0.0:+.1f}%"


def na(x):
    return "N/A" if x is None else x


def _tags(c, edge):
    return [t for t in c["tags"] if t not in EDGE_TAGS] + tag_edge(edge)


def single(c: dict, cfg: dict) -> dict:
    """One straight bet, including the underdog card with its moneyline and the prime-time card with its second lean."""
    me, dog = cfg["my_book"]["name"], "mine_ml" in c
    q, qm, q2 = c.pop("mine", None), c.pop("mine_ml", None), c.pop("mine_second", None)
    ml_book, second = c.pop("ml_book", None), c.pop("second", None)
    c["basis"] = {k: c[k] for k in BASIS if k in c}
    ml = f" | ML {fmt_odds(c['ml_price'])}" + (f" at {ml_book}" if ml_book != c["book"] else "") if dog and c["ml_price"] else ""
    there = f"{c['line']} at {c['book']}{ml}"
    if q:
        c |= {"pick_label": q["pick"], "line": q["line"], "book": me, "point": q["point"], "price": q["price"], "model_edge_pct": na(q["edge"]), "win_prob": q["p"], "confidence": q["confidence"], "tags": _tags(c, q["edge"])}
        if dog:
            price = fmt_odds(qm["price"]) if qm else "N/A"
            c |= {"ml_price": qm["price"] if qm else None, "pick_label": f"{q['pick']} / {price} ML", "line": f"{q['line']} | ML {price}"}
        b = c["basis"]["model_edge_pct"]
        if q["edge"] is not None and b != "N/A" and b - q["edge"] >= cfg["my_book_gap_pct"]:
            c["elsewhere"] = f"Better value: {there}, edge {pct(b)}"
    else:
        c |= {"line": f"No {me} line in today's feed", "book": "N/A", "price": None, "model_edge_pct": "N/A", "win_prob": None, "elsewhere": f"Picked from {there}, edge {pct(c['basis']['model_edge_pct'])}"}
        if dog:
            c["ml_price"] = None
    if second:
        c["secondary"] = f"{q2['pick']} ({fmt_odds(q2['price'])}, edge {pct(q2['edge'])})" if q2 else f"{second['pick']} (no {me} line; {fmt_odds(second['price'])} at {second['book']}, edge {pct(second['edge'])})"
    return c


def leg(x: dict, cfg: dict) -> dict:
    """One parlay leg. Without a line at my_book the price is empty and `elsewhere` names the book the pick came from."""
    me, q = cfg["my_book"]["name"], x.pop("mine", None)
    x["basis"] = {k: x[k] for k in ("pick", "point", "price", "book", "edge", "p") if k in x}
    if x["price"] is None:
        return x  # no sportsbook has posted this leg yet
    if not q:
        return x | {"price": None, "book": f"No {me} line", "elsewhere": f"{fmt_odds(x['price'])} at {x['book']}"} | ({"edge": "N/A"} if "p" in x else {})
    pick = q.get("pick")
    if not pick:  # a player prop or a points market: same words, my_book's number
        pick = x["pick"] if q["point"] == q["was"] else x["pick"].replace(f"{q['was']:g}", f"{q['point']:g}", 1)
    out = x | {"pick": pick, "price": q["price"], "book": me}
    if "point" in x:
        out["point"] = q["point"]
    if "p" in x:
        out |= {"p": q["p"], "edge": na(q["edge"])}
    elif "edge" in x:
        out["edge"] = q["edge"]
    return out


def multi(c: dict, cfg: dict, lg: str) -> dict:
    """A cross-game parlay: the legs, the payout and the edge at my_book. No payout is shown unless every leg has a line there."""
    me = cfg["my_book"]["name"]
    c["basis"] = {k: c[k] for k in BASIS if k in c}
    c["legs"] = L = [leg(x, cfg) for x in c["legs"]]
    c["matchup"] = ", ".join(x["pick"] for x in L)
    for x in L:  # the supporting lines name each leg
        c["supporting_metrics"] = [x["pick"] + t[len(x["basis"]["pick"]):] if t.startswith(x["basis"]["pick"] + ": ") else t for t in c["supporting_metrics"]]
    out = [x["pick"] for x in L if x["price"] is None]
    old = c["basis"]["combined"]
    if out:
        return c | {"pick_label": f"{len(L)}-leg parlay", "line": f"No {me} payout: it has no line for {' or '.join(out)}", "book": "N/A", "model_edge_pct": "N/A", "win_prob": None, "combined": None, "elsewhere": f"Picked from {fmt_odds(old['american'])} at the best price for each leg, edge {pct(c['basis']['model_edge_pct'])}"}
    px, ps = parlay([x["price"] for x in L]), [x["p"] for x in L]
    joint = None if None in ps else math.prod(ps)
    edge = None if joint is None else round(100 * (joint - px["implied"]), 2)
    c |= {"pick_label": f"{len(L)}-leg parlay, {fmt_odds(px['american'])}", "line": f"{px['decimal']:.2f} decimal / {fmt_odds(px['american'])}", "book": me, "model_edge_pct": na(edge), "win_prob": None if joint is None else round(joint, 4), "tags": _tags(c, edge),
          "combined": {"decimal": px["decimal"], "american": px["american"], "book_implied_prob": px["implied"], "model_joint_prob": None if joint is None else round(joint, 4)}}
    weak = min(L, key=lambda x: x["p"] or 0)
    c["biggest_risk"] = f"All {len(L)} legs must hit" + (f"; {weak['pick']} is the least likely at {100 * weak['p']:.0f}% in the model." if weak["p"] else ".")
    if lg == "nfl" and px["decimal"] <= 6:
        c["window_note"] = f"{me} pays less than +500 on these legs."
    return c


def sgp(b: dict, cfg: dict) -> dict:
    """A same-game parlay. The separate prices are never multiplied on the page."""
    me = cfg["my_book"]["name"]
    b["legs"] = L = [leg(x, cfg) for x in b["legs"]]
    b["pick_label"] = " + ".join(x["pick"] for x in L)
    if "target_note" in b:
        ps = [x["price"] for x in L]
        met = None if None in ps else math.prod(map(decimal, ps)) >= cfg["sgp_min_independent_decimal"][b["correlation"]]
        b["target_note"] = sgp_note(b["correlation"], met)
        if any("elsewhere" in x for x in L):
            b["target_note"] += f" {me} may not offer every leg."
    return b


def apply(p: dict, cfg: dict) -> dict:
    """picks.make() output in, the same picks at my_book out."""
    card = lambda c, lg: c if c.get("empty") else multi(c, cfg, lg) if "legs" in c else single(c, cfg)
    for lg in ("nfl", "cfb"):
        p[lg]["cards"] = [card(c, lg) for c in p[lg]["cards"]]
    for t in p.values():
        if isinstance(t, dict) and t.get("playing"):
            a, b, c = t["bets"]
            t["bets"] = [single(a, cfg) if not a.get("empty") else a, sgp(b, cfg), sgp(c, cfg)]
    me = cfg["my_book"]["name"]
    for name, c in [(f"{lg.upper()} {c['kind']}", c) for lg in ("nfl", "cfb") for c in p[lg]["cards"]] + [(f"{k} {b['kind']}", b) for k, t in p.items() if isinstance(t, dict) and t.get("playing") for b in t["bets"]]:
        for x in c.get("legs") or [c]:
            if "elsewhere" in x and x["price"] is None:
                p["fallbacks"].append(f"No {me} line: {name}, {x.get('pick') or x['pick_label']}")
    return p
