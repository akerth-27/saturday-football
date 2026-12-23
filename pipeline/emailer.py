"""email_body.html from dashboard_data.json. Tables and inline styles only: no scripts, images, SVG or web fonts."""
from __future__ import annotations
import html
from .common import TEAM_TABS, fmt_odds
from .config import TEAMS

F = "font-family:Arial,Helvetica,sans-serif;"
INK, MUTE, LINE, DARK, PAPER, WARN, WARNBG = "#14181d", "#4a5560", "#d3d8dd", "#12161c", "#e9ebee", "#6f4700", "#fdf0d5"
# Section heading: left bar colour, then the speed stripe across the top as (colour, width in percent). Colours are in DESIGN_SPEC.md.
STRIPES = {"NFL": ("#d50a0a", (("#d50a0a", 40), ("#0074ee", 35), ("#a5acaf", 25))),
           "Cincinnati Bengals": ("#fb4f14", (("#000000", 30), ("#fb4f14", 50), ("#000000", 20))),
           "Chicago Bears": ("#0b162a", (("#0b162a", 45), ("#5a6573", 30), ("#c83803", 25))),
           "CFB": ("#2b7a2f", (("#2b7a2f", 22), ("#ffffff", 3)) * 4),
           "Ohio State Buckeyes": ("#ba0c2f", (("#ba0c2f", 50), ("#ffffff", 8), ("#a7b1b7", 32), ("#10a352", 10))),
           "Late-week alerts": (MUTE, ((MUTE, 100),))}
FIVE = (("#0074ee", 20), ("#fb4f14", 20), ("#c83803", 20), ("#2b7a2f", 20), ("#ba0c2f", 20))


def pct(v) -> str:
    return v if not isinstance(v, (int, float)) else f"{round(v, 1) + 0.0:+.1f}%"


def record(x) -> str:
    return f"{x['w']}-{x['l']}" + (f"-{x['p']}" if x["p"] else "")


def line(c: dict) -> str:
    """The pick's line and edge at our sportsbook, and the better number elsewhere when it matters."""
    here = f"{c['book']}: {c['line']}. Model edge {pct(c['model_edge_pct'])}" if c["book"] != "N/A" else c["line"]
    if c.get("spread_line"):  # an underdog to win outright: the chance matters as much as the edge
        here += (f". Model chance to win {100 * c['win_prob']:.0f}%" if c["win_prob"] is not None else "") + f". Spread {c['spread_line']}"
    return here + (f". {c['elsewhere']}" if c.get("elsewhere") else "")


def leg_price(x: dict) -> str:
    return fmt_odds(x["price"]) if x["price"] is not None else f"{x['book']}, {x['elsewhere']}" if x.get("elsewhere") else x["book"]


def email(d: dict) -> str:
    e = lambda x: html.escape(str(x))
    m, url = d["meta"], d["meta"]["dashboard_url"] or "#"

    def play(c, fixture=True):
        cell = f'<tr><td style="{F}padding:12px 0;border-top:1px solid {LINE};font-size:15px;line-height:22px;color:{INK};">'
        if c.get("empty"):
            return f'{cell}<b>{e(c["kind"])}</b><br>{e(c["biggest_risk"])}</td></tr>'
        legs = "".join(f'<br>{e(x["pick"])} ({e(leg_price(x))}), {e(x["matchup"])}' for x in c.get("legs", []))
        where = legs or (f"<br>{e(c['matchup'])}, {e(c['kickoff_et'])}, {e(c['broadcast'])}" if fixture else "")
        tag = f' <span style="color:{WARN};">({e(", ".join(c["tags"]))})</span>' if c["tags"] else ""
        rb = f'. Roster: {e(c["roster_stability_badge"])}' if c.get("roster_stability_badge") else ""
        return (f'{cell}<span style="color:{MUTE};">{e(c["kind"])}</span>{tag}<br><b style="font-size:19px;line-height:26px;">{e(c["pick_label"])}</b>{where}<br>'
                f'<span style="color:{MUTE};">{e(line(c))}{rb}</span></td></tr>')

    def stripe(parts, h):
        cells = "".join(f'<td width="{w}%" height="{h}" bgcolor="{c}" style="background-color:{c};font-size:0;line-height:{h}px;">&nbsp;</td>' for c, w in parts)
        return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>{cells}</tr></table>'

    def sec(t, inner):
        bar, top = STRIPES[t]
        return (f'<tr><td style="padding:24px 16px 0;">{stripe(top, 8)}<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr><td width="6" bgcolor="{bar}" style="width:6px;background-color:{bar};font-size:0;">&nbsp;</td>'
                f'<td style="padding:12px 0 2px 14px;"><h2 style="{F}margin:0 0 8px;font-size:22px;line-height:27px;font-style:italic;color:{INK};">{e(t)}</h2><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{inner}</table></td></tr></table></td></tr>')

    button = (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr><td align="center" bgcolor="{DARK}" style="background-color:{DARK};padding:14px 26px;"><a href="{e(url)}" style="{F}font-size:17px;line-height:22px;font-weight:bold;color:#ffffff;text-decoration:none;">Open the full dashboard</a></td></tr></table>')

    para = lambda t: f'<tr><td style="{F}font-size:15px;line-height:23px;color:{INK};padding:0 0 8px;">{t}</td></tr>'
    note = lambda t: f'<tr><td bgcolor="{WARNBG}" style="{F}background-color:{WARNBG};font-size:14px;line-height:20px;color:{WARN};padding:10px 14px;border:1px solid {WARN};">{e(t)}</td></tr><tr><td height="10" style="font-size:0;line-height:10px;">&nbsp;</td></tr>'

    def call(t):
        if t["playing"]:
            h, b = t["header"], t["bets"][0]
            return para(f"<b>{e(h['matchup'])}</b><br>{e(h['kickoff_et'])}, {e(h['broadcast'])}. {e(h['spread'])}. Total {e(h['total'])}.") + para(e(t["preview"])) + play(b, fixture=False)
        o = t["off"]
        return para(f"<b>{e(o['reason'])}.</b> Record {e(o['record'])}. {e(o['last'])}. Next: {e(o['next'])}.")

    def bets(t):
        """Every bet for a team that plays today. A same-game parlay shows its legs and never a combined price."""
        h, out = t["header"], [f"{e(t['header']['matchup'])}, {e(t['header']['kickoff_et'])}, {e(t['header']['broadcast'])}. {e(t['preview'])}"]
        for b in t["bets"]:
            if "sgp_label" in b:
                body = "".join(f"<br>{e(x['pick'])}, {e(leg_price(x))}" for x in b["legs"]) + f'<br><span style="color:{WARN};">{e(b["sgp_label"])}</span>'
            else:
                body = f"<br><b>{e(b['pick_label'])}</b><br>{e(line(b))}"
            tag = f' <span style="color:{WARN};">({e(", ".join(b["tags"]))})</span>' if b.get("tags") else ""
            out.append(f'<span style="color:{MUTE};">{e(b["kind"])}</span>{tag}{body}')
        return "".join(map(para, out + [f"<b>Watch out:</b> {e(t['correlation_note'])}"] if t.get("correlation_note") else out))

    today = m.get("game_day", [])
    tab = lambda t: sec(TEAM_TABS[t["key"]][1], bets(d[t["tab"]]) if t["short"] in today and d[t["tab"]]["playing"] else call(d[t["tab"]]))
    group = lambda lg, playing: "".join(tab(t) for t in TEAMS if t["league"] == lg and (t["short"] in today) == playing)
    sc = d["scorecard"]["total"]
    ytd = (f"Season so far: {record(sc)}, {sc['units']:+.2f} units, average closing line value {pct(sc['clv']) if sc['clv'] is not None else 'N/A'}." if sc["graded"] else sc["note"])
    notes = (["SAMPLE DATA. Every line, pick, stat, result and player in this email is made up to show the layout."] if d["sample"] else []) + m["notices"]
    title = ("SAMPLE: " if d["sample"] else "") + (f"{' and '.join(today)} game day" if today else "Saturday Football")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="light"><meta name="supported-color-schemes" content="light"><title>{title}</title></head>
<body bgcolor="{PAPER}" style="margin:0;padding:0;background-color:{PAPER};color-scheme:light;"><div style="display:none;max-height:0;overflow:hidden;font-size:1px;line-height:1px;color:{PAPER};">{e(m['preheader'])}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{PAPER}" style="background-color:{PAPER};"><tr><td align="center" style="padding:20px 10px;">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" bgcolor="#ffffff" style="width:100%;max-width:600px;background-color:#ffffff;border:1px solid {LINE};">
<tr><td bgcolor="{DARK}" style="background-color:{DARK};padding:24px 24px 20px;"><h1 style="{F}margin:0 0 4px;font-size:30px;line-height:36px;font-style:italic;color:#ffffff;">{title}</h1><p style="{F}margin:0;font-size:14px;line-height:20px;color:#c5ccd3;">{e(m['subtitle'])} Updated: {e(m['updated_label'])}</p></td></tr>
<tr><td>{stripe(FIVE, 8)}</td></tr>
<tr><td style="padding:18px 24px 6px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{"".join(map(note, notes))}{para(e(m['email_snapshot']))}{para(e(ytd))}</table>
{button}<p style="{F}margin:8px 0 0;font-size:13px;line-height:19px;color:{MUTE};">The dashboard may update a little later than this email.</p></td></tr>
{group("nfl", True)}{group("cfb", True)}
{sec("NFL", "".join(map(play, d["nfl"]["cards"])))}{group("nfl", False)}
{sec("CFB", "".join(map(play, d["cfb"]["cards"])))}{group("cfb", False)}
{sec("Late-week alerts", "".join(para("&bull; " + e(a)) for a in d["alerts"]))}
<tr><td style="padding:24px 24px 0;">{button}</td></tr>
<tr><td style="padding:18px 24px 24px;"><p style="{F}margin:0;font-size:13px;line-height:19px;color:{MUTE};border-top:1px solid {LINE};padding-top:14px;">For entertainment purposes only.</p></td></tr>
</table></td></tr></table></body></html>"""
