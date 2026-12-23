#!/usr/bin/env python3
"""Pre-flight checks for one Saturday edition. Stands alone: standard library only, plus jsonschema when it is installed.

    python validate_run.py [--dir out] [--root .] [--draft-status STATUS] [--check-url] [--now UTC]

Reads  <dir>/dashboard_data.json, dashboard.html, email_body.html, weekly_snapshot.json; <root>/config, inputs, schemas
Writes <dir>/run_report.json
Exit   0 = safe to post the page and send the email. 1 = a check failed. 2 = an input file is missing or unreadable.

Every number is worked out again here. Nothing the build step says about itself is trusted.
"""
from __future__ import annotations
import argparse, json, math, re, sys, urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
SGP = "SGP — Verify live book quote & eligibility"
NONE_NOTED = ("None noted (no mention in past 6d)", "None noted (feed unavailable)")
GARBAGE = "FCS / Garbage-Time Starter-Pull Risk"
CARD_FIELDS = {"nfl": "pick_label matchup kickoff_et broadcast line book sharp_or_consensus_line model_edge_pct supporting_metrics analyst_pulse biggest_risk".split(),
               "cfb": "pick_label matchup bowl_or_week_label kickoff_et broadcast venue_type line book consensus_line model_edge_pct roster_stability_badge roster_note supporting_metrics analyst_pulse biggest_risk".split()}
CATEGORY = {"h2h": "side", "spreads": "side", "alternate_spreads": "side", "totals": "game total", "alternate_totals": "game total"}
STAT = r"(?:pass(?:ing)?|rush(?:ing)?|receiving|reception|receptions|completions?|attempts|carries|sacks?|interceptions?|td|tds|touchdowns?|yds|yards?)"
# "Name over 71.5 receiving yards", "anytime TD", "team passing yards over 200.5", "o/u 249.5 pass yds"
COLLEGE_PROPS = [re.compile(p, re.I) for p in (
    rf"\b(?:over|under|o|u|o/u)\s*\d+(?:\.\d+)?\s+(?:\w+\s+)?{STAT}\b", rf"\b{STAT}\s+(?:\w+\s+)?(?:over|under|o/u)\s*\d", r"\b(?:anytime|first|last)[- ](?:td|touchdown)", r"\bplayer_\w+", r"\bteam\s+(?:pass|rush|receiv)\w*\s+(?:yards|yds)",
    r"\b(?:to score|2\+ (?:tds|touchdowns))\b", r"\b\d{2,3}\+\s+(?:pass|rush|receiv)\w*")]
BLOCKED = [re.compile(rf"\b{p}\b", re.I) for p in ("First Take", "Undisputed", "Get Up", "Pardon the Interruption", "Around the Horn", "The Herd", "First Things First", "Speak for Yourself", "Stephen A", "Skip Bayless", "Colin Cowherd", "Nick Wright", "Shannon Sharpe", "Pat McAfee")]


def utc(s: str) -> datetime:
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def dec(a: int) -> float:
    return 1 + a / 100 if a > 0 else 1 + 100 / abs(a)


def amer(d: float) -> int:
    return round((d - 1) * 100) if d >= 2 else round(-100 / (d - 1))


def et_label(s: str) -> str:
    d = utc(s).astimezone(ET)
    return f"{d:%a, %b} {d.day}, {d.hour % 12 or 12}:{d:%M} {d:%p} {d:%Z}"


def sentences(t: str) -> int:
    return len([x for x in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])", t.strip()) if x])


def shingles(t: str, n: int = 8) -> set:
    w = re.findall(r"[a-z0-9.+%-]+", t.lower())
    return {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}


def texts(o):
    """Every string value in a nested structure."""
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from texts(v)
    elif isinstance(o, list):
        for v in o:
            yield from texts(v)


class Page(HTMLParser):
    """Tags, attributes and visible text of one HTML file."""
    def __init__(self, src: str):
        super().__init__()
        self.tags, self.links, self.text, self.island, self._in, self._skip = [], [], [], [], None, 0
        self.feed(src)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append((tag, a))
        if tag == "a":
            self.links.append(a.get("href") or "")
        if tag == "script":
            self._in = a.get("id") or "code"
        if tag == "style":
            self._skip += 1

    def handle_startendtag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_endtag(self, tag):
        if tag == "script":
            self._in = None
        if tag == "style":
            self._skip = max(0, self._skip - 1)

    def handle_data(self, data):
        if self._in == "weekly-data":
            self.island.append(data)
        elif not self._in and not self._skip:
            self.text.append(data)


class Run:
    def __init__(self, d, dash, mail, snap, cfg, notes, over, root, now):
        self.d, self.dash, self.mail, self.snap, self.cfg, self.notes, self.over, self.root, self.now = d, dash, mail, snap, cfg, notes, over, root, now
        self.m, self.run = d["meta"], utc(d["meta"]["run_timestamp_utc"])
        self.G = {g["id"]: g for lg in ("nfl", "cfb") for g in snap[lg]}
        self.G |= {g["id"]: g for g in snap["team_games"].values() if g} | self.G
        self.email, self.page = Page(mail), Page(dash)
        self.checks, self.warnings = {}, []

    def ok(self, name, problems):
        self.checks[f"{len(self.checks) + 1:02d}_{name}"] = {"pass": not problems, "problems": problems}

    def cards(self, lg):
        return self.d[lg]["cards"]

    def teams(self):
        return (("Bengals", self.d["bengals"], "CIN"), ("Bears", self.d["bears"], "CHI"), ("Ohio State", self.d["ohio_state"], "Ohio State"))

    # ---- checks ----
    def schema(self):
        try:
            import jsonschema
        except ImportError:
            self.warnings.append("jsonschema is not installed, so the schema check was skipped")
            return self.ok("schema", [])
        v = jsonschema.Draft202012Validator(json.loads((self.root / "schemas/dashboard_data.schema.json").read_text(encoding="utf-8")))
        bad = [f"/{'/'.join(map(str, e.absolute_path))}: {e.message[:140]}" for e in v.iter_errors(self.d)]
        led = self.root / "history_ledger.json"
        if led.exists():
            v = jsonschema.Draft202012Validator(json.loads((self.root / "schemas/history_ledger.schema.json").read_text(encoding="utf-8")))
            bad += [f"ledger /{'/'.join(map(str, e.absolute_path))}: {e.message[:140]}" for e in v.iter_errors(json.loads(led.read_text(encoding="utf-8")))]
        self.ok("schema", bad[:20])

    def window(self):
        bad = []
        for lg in ("nfl", "cfb"):
            end, start = utc(self.m["slate_end_utc"][lg]), utc(self.m["slate_start_utc"])
            seen = [("row " + r["game"], r["commence"], r["id"]) for r in self.d[lg]["rows"]]
            for c in self.cards(lg):
                seen += [(f"{lg.upper()} {c['kind']}", x["commence"], x["game_id"]) for x in (c.get("legs") or [c]) if not c.get("empty")]
            for name, t, i in seen:
                if not self.run < utc(t) <= end or utc(t) < min(start, end) and self.m["preview"]:
                    bad.append(f"{name} kicks off at {t}, outside {self.m['run_timestamp_utc']} to {self.m['slate_end_utc'][lg]}")
                if i not in self.G:
                    bad.append(f"{name}: game {i} is not in the snapshot")
                elif self.G[i]["commence"] != t:
                    bad.append(f"{name}: kickoff differs from the snapshot")
        nfl = min(self.snap["nfl"], key=lambda g: g["commence"], default=None)
        days = f": {' and '.join(self.m['game_day'])} Game Day" if self.m.get("game_day") else ""
        want = f"The Adam Bomb ({nfl['label'] if nfl else self.snap['slate_label']} Slate){days}"
        if self.m["email_subject"] != want:
            bad.append(f"the email subject is '{self.m['email_subject']}', but this slate is '{want}'")
        self.ok("game_window", bad)

    def kickoffs(self):
        bad = []
        for lg in ("nfl", "cfb"):
            for c in self.cards(lg):
                bad += [f"{c['kind']}: shows {x['kickoff_et']}, but {x['commence']} is {et_label(x['commence'])}" for x in (c.get("legs") or [c]) if not c.get("empty") and x["kickoff_et"] != et_label(x["commence"])]
        for n, t, _ in self.teams():
            if t["playing"] and t["header"]["kickoff_et"] != et_label(t["commence"]):
                bad.append(f"{n}: kickoff label is wrong")
        self.ok("eastern_time", bad)

    def fbs(self):
        bad = [f"{r['game']} is not FBS against FBS" for r in self.d["cfb"]["rows"] if not (r["home_is_fbs"] and r["away_is_fbs"])]
        t = self.d["ohio_state"]
        if t["playing"]:
            g = self.G[t["game_id"]]
            risk = not (g["home_is_fbs"] and g["away_is_fbs"]) or abs(g["consensus"].get("home_spread") or 0) >= 21
            if risk != (t["header"].get("flag") == GARBAGE):
                bad.append("Ohio State garbage-time flag does not match the opponent and spread")
        self.ok("fbs_only_and_garbage_flag", bad)

    def signs(self):
        bad = []
        for g in self.G.values():
            for b, x in g["books"].items():
                if "spreads" in x and "h2h" in x and abs(x["spreads"]["home_point"]) >= 2.5 and (x["spreads"]["home_point"] > 0) != (dec(x["h2h"]["home"]) > dec(x["h2h"]["away"])):
                    bad.append(f"{b}, game {g['id']}: spread {x['spreads']['home_point']:+g} disagrees with its moneyline")
        dog = self.cards("nfl")[1]
        if not dog.get("empty"):
            g = self.G[dog["game_id"]]
            if dog["side"] != "home" or g["neutral"] or g["consensus"].get("home_spread", 0) < 0.5 or dog["basis"]["point"] < 0.5:
                bad.append("Home Dog is not a home underdog in sportsbook sign")
        dog = self.cards("cfb")[1]
        if self.d["cfb"]["cards"][1]["kind"] != "Underdog of the Week":
            bad.append("the second college card is not named Underdog of the Week")
        if not dog.get("empty"):
            home = self.G[dog["game_id"]]["consensus"].get("home_spread") or 0
            if dog["market"] != "h2h" or dog["basis"]["price"] < 100 or home * (1 if dog["side"] == "home" else -1) < 0.5:
                bad.append("Underdog of the Week is not a betting underdog to win outright")
        self.ok("spread_sign", bad)

    def prices(self):
        """Every pick was chosen at a real price at a real, allowed book (`basis`), and is shown at my_book's own number, or says that my_book has none.
        Both edges must follow from the model chance at that number."""
        bad, allow, me, gap = [], self.cfg["book_allowlist"], self.cfg["my_book"], self.cfg["my_book_gap_pct"]
        MAIN = ("spreads", "h2h", "totals")

        def at(b, market, side):
            return None if market == "h2h" else b["point"] if market == "totals" else b["home_point"] * (1 if side == "home" else -1)

        def text(market, side, pt):
            return "ML" if market == "h2h" else f"{side[0].upper()} {pt:g}" if market == "totals" else f"{pt:+g}" if pt else "PK"

        def edge(name, e, p, price):
            if p is None:
                return bad.append(f"{name}: an edge is shown without a model probability") if e not in ("N/A", None) else None
            if e in ("N/A", None) or abs(e - 100 * (p - 1 / dec(price))) > 0.03:
                bad.append(f"{name}: edge {e} does not equal {100 * (p - 1 / dec(price)):.2f}")

        def chosen(name, o, market, side, g):
            b = {n: b for n, b in g["books"].items() if not allow or b.get("key") in allow}.get(o["book"], {}).get(market)
            if not b:
                bad.append(f"{name}: no {market} price at {o['book']} in the snapshot")
            elif b[side] != o["price"] or at(b, market, side) != o["point"]:
                bad.append(f"{name}: chosen at {o['point']} / {o['price']}, snapshot has {at(b, market, side)} / {b[side]}")

        def shown(name, x, market, side, g):
            """True when my_book has this bet and its own number is on the page."""
            b = next((b for b in g["books"].values() if b.get("key") == me["key"]), {}).get(market)
            if not b:
                if x["price"] is not None or not x.get("elsewhere"):
                    bad.append(f"{name}: {me['name']} has no line, but the page shows {x['price']} at {x['book']}")
                return False
            if (x["price"], x["point"], x["book"]) != (b[side], at(b, market, side), me["name"]):
                bad.append(f"{name}: shows {x['point']} / {x['price']} at {x['book']}, {me['name']} has {at(b, market, side)} / {b[side]}")
            return True

        def chance(name, x, p, g):
            """The model chance must be the one for my_book's number, not for the number the pick was chosen at."""
            q = next((q for q in g["house_bets"] if (q["market"], q["side"]) == (x["market"], x["side"])), {})
            if p != q.get("p"):
                bad.append(f"{name}: model chance {p} is not the one for {me['name']}'s number ({q.get('p')})")

        singles = [(c["kind"], c) for lg in ("nfl", "cfb") for c in self.cards(lg)] + [(f"{n} Bet 1", t["bets"][0]) for n, t, _ in self.teams() if t["playing"]]
        for name, c in singles:
            if c.get("empty"):
                continue
            for x in c.get("legs") or [c]:
                g, o, many = self.G[x["game_id"]], x["basis"], "legs" in c
                if x["market"] not in MAIN or not many and o["price"] < -200 and "Dog" not in name and "Underdog" not in name:
                    bad.append(f"{name}: alternate line or juice worse than -200")
                chosen(name, o, x["market"], x["side"], g)
                edge(f"{name} (chosen)", o["edge" if many else "model_edge_pct"], o["p" if many else "win_prob"], o["price"])
                if shown(name, x, x["market"], x["side"], g):
                    p = x["p" if many else "win_prob"]
                    edge(name, x["edge" if many else "model_edge_pct"], p, x["price"])
                    chance(name, x, p, g)
                    want = text(x["market"], x["side"], x["point"])
                    if not many and not c["line"].startswith(f"{want} ({x['price']:+d})"):
                        bad.append(f"{name}: line reads \"{c['line']}\", expected {want} ({x['price']:+d})")
                    if want.lstrip("OU ") not in (x["pick"] if many else c["pick_label"]):
                        bad.append(f"{name}: the pick does not name {me['name']}'s number {want}")
                    if not many and "N/A" not in (o["model_edge_pct"], c["model_edge_pct"]) and (o["model_edge_pct"] - c["model_edge_pct"] >= gap) != bool(c.get("elsewhere")):
                        bad.append(f"{name}: the note about a better number elsewhere is wrong")
            if "spread_line" in c:
                b = next((b for b in self.G[c["game_id"]]["books"].values() if b.get("key") == me["key"]), {}).get("spreads")
                want = f"{text('spreads', c['side'], at(b, 'spreads', c['side']))} ({b[c['side']]:+d})" if b else "N/A"
                if c["spread_line"] != want:
                    bad.append(f"{name}: spread {c['spread_line']}, {me['name']} has {want}")
            if "ml_price" in c:
                ml = next((b for b in self.G[c["game_id"]]["books"].values() if b.get("key") == me["key"]), {}).get("h2h", {}).get(c["side"]) if c["price"] is not None else None
                if c["ml_price"] != ml:
                    bad.append(f"{name}: moneyline {c['ml_price']}, {me['name']} has {ml}")
        for n, t, _ in self.teams():
            if t["playing"]:
                g = self.G[t["game_id"]]
                for x in t["bets"][1]["legs"]:
                    if x["basis"]["price"] is not None:
                        chosen(f"{n} Bet 2", x["basis"], x["market"], x["side"], g)
                        shown(f"{n} Bet 2", x, x["market"], x["side"], g)
                bad += [f"{n} Bet 3: {x['pick']} shows a price at {x['book']}, not {me['name']}" for x in t["bets"][2]["legs"] if x["price"] is not None and x["book"] != me["name"]]
        for lg in ("nfl", "cfb"):
            for r in self.d[lg]["rows"]:
                b = next((b for b in self.G[r["id"]]["books"].values() if b.get("key") == me["key"]), {})
                if (r["spread"], r["total"]) != (b.get("spreads", {}).get("home_point"), b.get("totals", {}).get("point")):
                    bad.append(f"{r['game']}: table shows {r['spread']} / {r['total']}, which are not {me['name']}'s numbers")
                if r["price"] is not None and r["book"] != me["name"]:
                    bad.append(f"{r['game']}: table shows a price at {r['book']}")
        self.ok("prices_and_edges", bad)

    def fields(self):
        bad = []
        for lg in ("nfl", "cfb"):
            cs = self.cards(lg)
            if len(cs) != 4:
                bad.append(f"{lg}: {len(cs)} cards")
            for c in cs:
                bad += [f"{c['kind']}: {k} is missing" for k in CARD_FIELDS[lg] if c.get(k) in (None, "")]
                if len(c["supporting_metrics"]) != 3:
                    bad.append(f"{c['kind']}: {len(c['supporting_metrics'])} supporting metrics")
                e = c["model_edge_pct"]
                if not c.get("empty") and c["book"] != "N/A" and ((e == "N/A") != ("Qualitative Lean" in c["tags"]) or (e != "N/A" and (round(e, 1) <= 0) != ("Low-Edge Lean" in c["tags"]))):
                    bad.append(f"{c['kind']}: edge {e} carries the wrong label {c['tags']}")
        self.ok("card_fields", bad)

    def unique(self):
        bad = []
        for lg, own, ex in (("nfl", {"CIN", "CHI"}, (0, 1, 2)), ("cfb", {"Ohio State"}, (0, 1))):
            cs = self.cards(lg)
            ids = [cs[i]["game_id"] for i in (0, 1, 3) if not cs[i].get("empty")]
            if len(set(ids)) != len(ids):
                bad.append(f"{lg}: Cards 1, 2 and 4 share a game")
            for i in ex:
                for x in cs[i].get("legs") or [cs[i]]:
                    g = self.G.get(x.get("game_id"))
                    if g and (hit := own & {g["home"]["key"], g["away"]["key"]}):
                        bad.append(f"{cs[i]['kind']}: {' and '.join(sorted(hit))} may only appear on Card 4")
            for x in cs[2].get("legs") or []:
                if (x["game_id"] in ids) != bool(x["also_featured"]):
                    bad.append(f"{cs[2]['kind']}: {x['pick']} has the wrong Also Featured tag")
        self.ok("game_uniqueness", bad)

    @staticmethod
    def payout(o, X):
        d, ps, k, j = math.prod(dec(x["price"]) for x in X), [x["p"] for x in X], o["combined"], o["combined"]["model_joint_prob"]
        bad = []
        if abs(d - k["decimal"]) > 1e-3 or k["american"] != amer(d): bad.append(f"combined price should be {d:.4f} / {amer(d):+d}")
        if f"{amer(d):+d}" not in o["pick_label"]: bad.append("the pick does not name its payout")
        if abs(k["book_implied_prob"] - 1 / d) > 1e-4: bad.append("book implied chance is wrong")
        if (j is None) != (None in ps) or (j is not None and abs(j - math.prod(ps)) > 1e-3): bad.append("model joint chance is wrong")
        if j is not None and abs(o["model_edge_pct"] - 100 * (j - 1 / d)) > 0.05: bad.append("parlay edge is wrong")
        return bad

    def parlay(self, name, c, sizes, lo, hi, markets, floor):
        if c.get("empty"):
            if "Thin Slate" not in c["pick_label"]:
                self.warnings.append(f"{name}: {c['biggest_risk']}")
            return []
        L, bad, me = c["legs"], [], self.cfg["my_book"]["name"]
        B = [x["basis"] for x in L]
        d = math.prod(dec(x["price"]) for x in B)
        if len(L) not in sizes and not (c["kind"] == f"Thin Slate — {len(L)}-Leg Parlay" and len(L) >= 2): bad.append(f"{len(L)} legs")
        if len({x["game_id"] for x in L}) != len(L): bad.append("two legs share a game")
        if not lo < d <= hi: bad.append(f"combined decimal {d:.3f} is outside {lo} to {hi}")
        for o, X, who in ((c["basis"], B, "chosen"), (c, L, me)):
            if o["combined"] is None:
                if all(x["price"] is not None for x in X): bad.append(f"{who}: the payout is missing")
                continue
            if any(x["price"] is None for x in X):
                bad.append(f"{who}: a payout is shown, but a leg has no price"); continue
            bad += [f"{who}: {b}" for b in self.payout(o, X)]
        bad += [f"{x['pick']}: {x['market']} is not allowed" for x in L if x["market"] not in markets]
        bad += [f"{x['pick']}: edge {x['edge']} is under the {floor} floor" for x in B if x["edge"] != "N/A" and x["edge"] < floor]
        return [f"{name}: {b}" for b in bad]

    def parlays(self):
        n, c = self.cfg["parlay_nfl"], self.cfg["parlay_cfb"]
        bad = self.parlay("NFL parlay", self.cards("nfl")[2], (3, 4), n["min_decimal"], n["max_decimal"], {"spreads", "totals", "h2h"}, n["leg_edge_floor_pct"])
        bad += self.parlay("College parlay", self.cards("cfb")[2], (4,), 1.0, c["max_decimal"], {"spreads", "h2h"}, c["leg_edge_floor_pct"])
        bad += [f"College parlay: {x['basis']['pick']} at {x['basis']['price']} is worse than {c['worst_price']}" for x in self.cards("cfb")[2].get("legs") or [] if x["basis"]["price"] < c["worst_price"]]
        self.ok("parlay_math", bad)

    def roster(self):
        """Score the rosters again from overrides.json."""
        W, ro, bad = {"qb_out": 2, "head_coach_change": 2, "coordinator_change": 1, "multiple_opt_outs": 1, "backup_qb_out": 1}, self.over.get("roster", {}), []

        def badge(t):
            o = ro.get(t)
            if not o:
                return "Not checked"
            s = sum(w for k, w in W.items() if o.get(k)) - (1 if o.get("head_coach_change") and o.get("internal_promotion") else 0)
            return "High Risk" if o.get("qb_out") or s >= 2 else "Moderate" if s else "Stable"

        for i, c in enumerate(self.cards("cfb")):
            if c.get("empty"):
                continue
            relaxed = "Caution — Thin Slate Fallback" in c["tags"]
            for x in c.get("legs") or [c]:
                g = self.G[x["game_id"]]
                if x["side"] in ("home", "away"):
                    b, o = badge(g[x["side"]]["key"]), badge(g["away" if x["side"] == "home" else "home"]["key"])
                    shown = x["badge"] if "legs" in c else x["backed_stability"]
                    if shown != b: bad.append(f"{c['kind']}: badge says {shown}, the rubric gives {b}")
                    if "legs" not in c and x["opp_stability"] != o: bad.append(f"{c['kind']}: opponent badge says {x['opp_stability']}, the rubric gives {o}")
                    if "legs" not in c and o == "High Risk" and "spread" not in c["roster_note"].lower(): bad.append(f"{c['kind']}: no note on whether the spread already moved")
                    back = [b]
                else:
                    back = [badge(g["home"]["key"]), badge(g["away"]["key"])]
                if i in (0, 2) and (("High Risk" in back and not relaxed) or "Not checked" in back):
                    bad.append(f"{c['kind']}: backs a team that is {' / '.join(back)}")
                if i == 1 and (ro.get(g[x["side"]]["key"]) or {}).get("qb_out"):
                    bad.append(f"{c['kind']}: the starting quarterback is out")
        self.ok("roster_stability", bad)

    def gates(self):
        bad, need = [], self.cfg["sgp_min_independent_decimal"]
        for n, t, key in self.teams():
            g = self.snap["team_games"].get(key)
            if n in self.m.get("game_day", []) and not (t["playing"] and utc(t["commence"]).astimezone(ET).date() == self.run.astimezone(ET).date()):
                bad.append(f"{n}: this is their game-day edition, but the tab has no priced game today")
            out = key == "Ohio State" and (self.over.get("ohio_state") or {}).get("status") == "opted_out"
            want = bool(g and g["bets"] and not out)
            if t["playing"] != want:
                bad.append(f"{n}: the tab says playing={t['playing']}, the schedule says {want}")
            if not t["playing"]:
                if t.get("bets"): bad.append(f"{n}: bets without a game")
                continue
            if not self.run < utc(t["commence"]) <= self.run + timedelta(hours=168): bad.append(f"{n}: game is outside 168 hours")
            if not 1 <= sentences(t["preview"]) <= 2: bad.append(f"{n}: preview has {sentences(t['preview'])} sentences")
            if not t.get("correlation_note"): bad.append(f"{n}: correlation note is missing")
            _, b2, b3 = t["bets"]
            if b2["sgp_label"] != SGP or b3["sgp_label"] != SGP: bad.append(f"{n}: SGP label is missing")
            if len(b2["legs"]) != 2 or len(b3["legs"]) != 3: bad.append(f"{n}: wrong number of legs")
            if len({CATEGORY.get(x["market"], x["market"]) for x in b3["legs"]}) != 3: bad.append(f"{n} Bet 3: legs are not from three market categories")
            for b in (b2, b3):
                if {"combined", "price", "decimal", "american"} & b.keys(): bad.append(f"{n}: a same-game parlay carries a combined price")
            ps = [x["basis"]["price"] for x in b3["legs"]]
            if None not in ps:
                met = math.prod(map(dec, ps)) >= need[b3["correlation"]]
                if met != b3["clears_haircut"]: bad.append(f"{n} Bet 3: correlation screen is wrong")
                if not met: self.warnings.append(f"{n} Bet 3: the separate prices may not survive the correlation haircut")
        self.ok("team_tabs", bad)

    def ohio(self):
        """No college player props and no team yardage props anywhere: college tab, Ohio State tab or email."""
        if self.m["prop_mode"] != "ohio_legal":
            return self.ok("ohio_legal", [])
        bad, d = [], self.d
        osu = d["ohio_state"]
        for c in self.cards("cfb") + (osu.get("bets") or []):
            for x in c.get("legs") or [c]:
                if str(x.get("market", "")).startswith("player_") or re.search(r"pass|rush|recei|reception|yards", str(x.get("market", ""))):
                    bad.append(f"{c['kind']}: market {x['market']}")
        # Only betting text is scanned: season stats and injury news in prose are allowed.
        bets = [t for c in self.cards("cfb") + (osu.get("bets") or []) for t in texts({k: v for k, v in c.items() if k not in ("supporting_metrics",)})]
        words = bets + list(texts([d["cfb"]["overview"], osu.get("preview") or "", osu.get("header") or {}, [r["best_bet"] for r in d["cfb"]["rows"]]]))
        heads, seen, now = {"NFL", "Cincinnati Bengals", "Chicago Bears", "CFB", "Ohio State Buckeyes", "Late-week alerts"}, set(), None
        for t in self.email.text:  # section order differs between Saturday and game-day emails
            if t.strip() in heads: now = t.strip(); seen.add(now)
            words += [t] if now in ("CFB", "Ohio State Buckeyes") else []
        bad += [f"email section \"{h}\" is missing, so it could not be scanned" for h in sorted(heads - seen)]
        words += d["alerts"]
        for t in words:
            bad += [f"college prop language: \"{m.group(0)}\"" for r in COLLEGE_PROPS for m in [r.search(t)] if m]
        self.ok("ohio_legal", sorted(set(bad)))

    def analysts(self):
        bad, all_text = [], " ".join(texts({k: v for k, v in self.d.items() if k != "audit"}))
        bad += [f"blocked show or personality: {m.group(0)}" for r in BLOCKED for m in [r.search(all_text)] if m]
        shows = {lg: set(self.cfg["podcasts"][lg]) | set(self.cfg["reporters"][lg]) for lg in ("nfl", "cfb")}
        ns = self.notes.get("notes", [])
        for n in ns:
            age = self.run - utc(n["published_at_utc"])
            if n["show"] not in shows["nfl"] | shows["cfb"]: bad.append(f"note from a show that is not allowed: {n['show']}")
            if not timedelta(0) <= age <= timedelta(days=self.cfg["podcast_max_age_days"]): self.warnings.append(f"podcast note ignored, outside {self.cfg['podcast_max_age_days']} days: {n['episode_title']}")
        pulses = [(lg, c["kind"], c["analyst_pulse"]) for lg in ("nfl", "cfb") for c in self.cards(lg) if not c.get("empty") and "legs" not in c]
        pulses += [("cfb" if key == "Ohio State" else "nfl", n, t["bets"][0]["analyst_pulse"]) for n, t, key in self.teams() if t["playing"]]
        for lg, k, p in pulses:
            if p not in NONE_NOTED and not any(p == f"{n['show']}: {n['key_stat_or_injury']}" and n["show"] in shows[lg] for n in ns):
                bad.append(f"{k}: analyst line does not match a note in podcast_notes.json")
        said = [x["pick_label"].lower() for lg in ("nfl", "cfb") for x in self.cards(lg)]
        bad += [f"{k}: repeats a show's pick" for _, k, p in pulses if p not in NONE_NOTED and re.search(r"\b(?:pick|likes|taking|lock|bet)\b", p, re.I) and any(s in p.lower() for s in said)]
        self.ok("analyst_allowlist", bad)

    def weather(self):
        bad = []
        for lg in ("nfl", "cfb"):
            for r in self.d[lg]["rows"]:
                t, shut = r["weather_text"], r["roof_type"] in ("dome", "retractable_closed")
                if shut and t != "Indoor / Roof Closed": bad.append(f"{r['game']}: indoor game shows \"{t}\"")
                if r["roof_type"] == "retractable_unknown" and t != "Roof Status Unconfirmed": bad.append(f"{r['game']}: roof is unknown but shows \"{t}\"")
                if self.G[r["id"]]["weather"] and r["roof_type"] not in ("outdoor", "retractable_open"): bad.append(f"{r['game']}: weather applied under a roof")
            for c in self.cards(lg):
                g = self.G.get(c.get("game_id"))
                if g and g["roof_type"] not in ("outdoor", "retractable_open") and re.search(r"wind|precip|rain", c.get("environment", "") + c["biggest_risk"], re.I): bad.append(f"{c['kind']}: weather used for an indoor game")
        self.ok("roof_and_weather", bad)

    def overlap(self):
        """The overview may not repeat card copy: eight words in a row counts as a copy."""
        bad = []
        for lg in ("nfl", "cfb"):
            o = " ".join(texts(self.d[lg]["overview"]))
            for c in self.cards(lg):
                if c.get("empty"):
                    continue
                own = {t for x in (c.get("legs") or [c]) for t in shingles(f"{x['matchup']}, {x['kickoff_et']}, {x['broadcast']}")}  # the fixture itself may appear in both
                hit = (shingles(o) & shingles(" . ".join([*c["supporting_metrics"], c["biggest_risk"], c.get("roster_note", "")]))) - own
                if hit:
                    bad.append(f"{c['kind']}: overview repeats \"{sorted(hit)[0]}\"")
            n = sentences(self.d[lg]["overview"]["lead"])
            if not 1 <= n <= 3: bad.append(f"{lg}: overview lead has {n} sentences")
            if not 3 <= len(self.d[lg]["overview"]["highlights"]) <= 4: bad.append(f"{lg}: overview has {len(self.d[lg]['overview']['highlights'])} bullets")
        self.ok("overview_not_copied", bad)

    def page_safe(self):
        bad, p = [], self.page
        if [json.loads("".join(p.island) or "null")] != [self.d]: bad.append("the data inside dashboard.html is not dashboard_data.json")
        for t, a in p.tags:
            src = a.get("src") or (a.get("href") if t == "link" else None)
            if src and not src.startswith("data:"): bad.append(f"<{t}> loads {src[:60]}")
        code = re.sub(r'<script id="weekly-data".*?</script>', "", self.dash, flags=re.S)
        if re.search(r"\.innerHTML|insertAdjacentHTML|document\.write", code): bad.append("the page writes raw HTML")
        for t in ("NFL", "Cincinnati Bengals", "Chicago Bears", "CFB", "Ohio State Buckeyes"):
            if f'"{t}",()=>' not in code: bad.append(f"tab \"{t}\" is missing")
        self.ok("dashboard_safe", bad)

    def email_safe(self):
        bad, e, n = [], self.email, len(self.mail.encode("utf-8"))
        tags = {t for t, _ in e.tags}
        bad += [f"<{t}> is not allowed in the email" for t in ("script", "svg", "style", "link", "img", "iframe", "form", "video") if t in tags]
        if n >= self.cfg["email_max_bytes"]: bad.append(f"email is {n} bytes, limit {self.cfg['email_max_bytes']}")
        if any(k.startswith("on") for _, a in e.tags for k in a): bad.append("inline event handler")
        if re.search(r"javascript:|data:image|@font-face", self.mail, re.I): bad.append("script link, embedded image or web font")
        if "color-scheme" not in self.mail: bad.append("no color-scheme for dark mode")
        if "max-width:600px" not in self.mail: bad.append("no 600px layout")
        if "display:none" not in self.mail: bad.append("no hidden preheader")
        if self.m["dashboard_url"] not in e.links: bad.append("the button does not link to dashboard_url")
        t = " ".join(e.text)
        bad += [f"\"{x}\" is missing from the email" for x in ["For entertainment purposes only", self.m["updated_label"]] + [c["pick_label"] for lg in ("nfl", "cfb") for c in self.cards(lg) if not c.get("empty")] if x not in t]
        self.ok("email_safe", bad)
        self.email_bytes = n

    def url(self, live):
        u, bad = self.m["dashboard_url"], []
        if not re.match(r"https://[^\s/]+\.[^\s]+", u or ""):
            bad.append("dashboard_url is not set, so the email button goes nowhere")
        elif live:
            try:
                with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "saturday-football-dashboard/1.0"}), timeout=20) as r:
                    if r.status != 200: bad.append(f"dashboard_url answered {r.status}")
            except Exception as x:  # noqa: BLE001
                bad.append(f"dashboard_url did not load: {type(x).__name__}")
        self.ok("dashboard_url", bad)

    def fresh(self):
        """Old data is a visible warning, not a failure. A missing warning is the failure."""
        bad, lim = [], self.m["freshness_hours"]
        note, mail = " ".join(self.m["notices"]), " ".join(self.email.text)
        for k, name in (("odds", "Stale lines"), ("weather", "Stale forecast")):
            t = self.m[f"{k}_captured_utc"]
            if t and self.run - utc(t) > timedelta(hours=lim[k]):
                self.warnings.append(f"{k} data is {(self.run - utc(t)).total_seconds() / 3600:.1f} hours old, target {lim[k]}")
                if name not in note and not (k == "odds" and self.m["preview"]): bad.append(f"{k} is stale but the page has no warning")
        bad += [f"notice is missing from the email: {n[:60]}" for n in self.m["notices"] if n not in mail]
        if not self.m["odds_captured_utc"]:
            self.warnings.append("there is no odds feed in this run")
        c = self.snap.get("odds_credits")
        if c is None:
            self.warnings.append("The Odds API was not called, so its credit balance is unknown")
        elif c["remaining"] < self.cfg["odds_credit_reserve"]:
            self.warnings.append(f"only {c['remaining']} Odds API credits are left this month")
        n = len(set(self.cfg["book_allowlist"] + self.cfg["sharp_books"]))
        if n > 10: bad.append(f"{n} books requested: more than 10 counts as two regions and doubles the cost")
        self.warnings += [x for x in self.d["audit"]["fallbacks"] if x.startswith(f"No {self.cfg['my_book']['name']} line")]
        self.ok("freshness_and_credits", bad)

    def all(self, live):
        for f in (self.schema, self.window, self.kickoffs, self.fbs, self.signs, self.prices, self.fields, self.unique, self.parlays, self.roster, self.gates, self.ohio, self.analysts, self.weather, self.overlap, self.page_safe, self.email_safe, self.fresh):
            try:
                f()
            except Exception as x:  # noqa: BLE001 - a check that cannot run is a failed check
                self.ok(f.__name__, [f"check crashed: {type(x).__name__}: {x}"])
        self.url(live)
        return all(c["pass"] for c in self.checks.values())


def main() -> int:
    a = argparse.ArgumentParser(description="Validate one Saturday edition and write run_report.json")
    here = Path(__file__).resolve().parent
    a.add_argument("--dir", type=Path, default=here / "out")
    a.add_argument("--root", type=Path, default=here)
    a.add_argument("--draft-status", choices=["sent", "skipped_no_recipients", "created", "skipped_no_mcp", "html_only", "skipped_validation_failed", "skipped_preview"], help="record what happened to the email")
    a.add_argument("--check-url", action="store_true", help="also load dashboard_url over the network")
    a = a.parse_args()
    read = lambda f: json.loads(f.read_text(encoding="utf-8"))
    try:
        d, snap = read(a.dir / "dashboard_data.json"), read(a.dir / "weekly_snapshot.json")
        dash, mail = ((a.dir / n).read_text(encoding="utf-8") for n in ("dashboard.html", "email_body.html"))
        cfg, notes, over = read(a.root / "config/settings.json"), read(a.root / "inputs/podcast_notes.json"), read(a.root / "inputs/overrides.json")
    except (OSError, ValueError) as x:
        (a.dir / "run_report.json").write_text(json.dumps({"all_passed": False, "gmail_draft_status": "skipped_validation_failed", "error": f"{type(x).__name__}: {x}"}, indent=1), encoding="utf-8") if a.dir.exists() else None
        print(f"CANNOT VALIDATE: {type(x).__name__}: {x}")
        return 2
    if d.get("sample"):
        print("CANNOT VALIDATE: this is the sample edition")
        return 2
    r = Run(d, dash, mail, snap, cfg, notes, over, a.root, datetime.now(timezone.utc))
    good, m, au = r.all(a.check_url), d["meta"], d["audit"]
    log = a.root / "data/sent_editions.json"  # edition dates only, never an address: the repository is public
    sent = read(log) if log.exists() else {}
    draft = "skipped_validation_failed" if not good else "skipped_preview" if m["preview"] else "html_only" if cfg["email_mode"] == "html_only" else "already_sent" if m["edition_date"] in sent else a.draft_status or ("ready_to_send" if cfg["email_mode"] == "auto_send" else "ready_to_draft")
    if draft == "sent":
        log.write_text(json.dumps(sent | {m["edition_date"]: r.now.strftime("%Y-%m-%dT%H:%M:%SZ")}, indent=1), encoding="utf-8")
    report = {"all_passed": good, "gmail_draft_status": draft, "validated_at_utc": r.now.strftime("%Y-%m-%dT%H:%M:%SZ")} | {k: m[k] for k in ("run_timestamp_utc", "slate_start_utc", "slate_end_utc", "season_year", "nfl_phase", "cfb_phase", "cfb_primetime_window", "prop_mode", "preview", "dashboard_url", "odds_captured_utc", "weather_captured_utc")} | {
        "email_mode": cfg["email_mode"], "email_bytes": getattr(r, "email_bytes", None), "odds_credits": au["odds_credits"], "books_sampled": au["books_sampled"], "fallbacks_triggered": au["fallbacks"], "missing_metrics": au["missing_metrics"], "feeds": au["feeds"], "failed_feeds": au["failed_feeds"],
        "data_versions": au["data_versions"], "warnings": r.warnings, "checks": r.checks}
    (a.dir / "run_report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    for k, c in r.checks.items():
        print("PASS" if c["pass"] else "FAIL", k, "; ".join(c["problems"]))
    for w in r.warnings:
        print("WARN", w)
    print(f"{'PASSED' if good else 'FAILED'}. Email: {draft}. Subject: {m.get('email_subject', 'N/A')}")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
