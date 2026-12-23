"""email_body.html from dashboard_data.json. Tables and inline styles only: no scripts, images, SVG or web fonts."""
from __future__ import annotations
import html
from .common import fmt_odds
from .config import TEAMS

F = "font-family:Arial,Helvetica,sans-serif;"
INK, MUTE, LINE, TURF, WARN, WARNBG = "#12201a", "#4e5e56", "#d5ddd8", "#14532f", "#6f4700", "#fdf0d5"


def pct(v) -> str:
    return v if not isinstance(v, (int, float)) else f"{round(v, 1) + 0.0:+.1f}%"


def record(x) -> str:
    return f"{x['w']}-{x['l']}" + (f"-{x['p']}" if x["p"] else "")


def email(d: dict) -> str:
    e = lambda x: html.escape(str(x))
    m, url = d["meta"], d["meta"]["dashboard_url"] or "#"

    def play(c):
        cell = f'<tr><td style="{F}padding:12px 0;border-top:1px solid {LINE};font-size:15px;line-height:22px;color:{INK};">'
        if c.get("empty"):
            return f'{cell}<b>{e(c["kind"])}</b><br>{e(c["biggest_risk"])}</td></tr>'
        legs = "".join(f'<br>{e(x["pick"])} ({e(fmt_odds(x["price"]))}), {e(x["matchup"])}' for x in c.get("legs", []))
        where = legs or f"<br>{e(c['matchup'])}, {e(c['kickoff_et'])}, {e(c['broadcast'])}"
        tag = f' <span style="color:{WARN};">({e(", ".join(c["tags"]))})</span>' if c["tags"] else ""
        first, bar, ml = c["best_line"].partition(" | ")
        price = e(first) + ("" if legs else f" at {e(c['best_book'])}") + (e(f"{bar}{ml}") if bar else "")
        rb = f'. Roster: {e(c["roster_stability_badge"])}' if c.get("roster_stability_badge") else ""
        return (f'{cell}<span style="color:{MUTE};">{e(c["kind"])}</span>{tag}<br><b style="font-size:19px;line-height:26px;">{e(c["pick_label"])}</b>{where}<br>'
                f'<span style="color:{MUTE};">{price}. {e(c["my_line"]) + ". " if c.get("my_line") else ""}Model edge {e(pct(c["model_edge_pct"]))}{rb}</span></td></tr>')

    def sec(t, inner):
        return f'<tr><td style="padding:22px 24px 6px;"><h2 style="{F}margin:0 0 8px;font-size:20px;line-height:26px;color:{TURF};">{e(t)}</h2><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{inner}</table></td></tr>'

    para = lambda t: f'<tr><td style="{F}font-size:15px;line-height:23px;color:{INK};padding:0 0 8px;">{t}</td></tr>'
    note = lambda t: f'<tr><td bgcolor="{WARNBG}" style="{F}background-color:{WARNBG};font-size:14px;line-height:20px;color:{WARN};padding:10px 14px;border:1px solid {WARN};">{e(t)}</td></tr><tr><td height="10" style="font-size:0;line-height:10px;">&nbsp;</td></tr>'

    def call(t):
        if t["playing"]:
            h, b = t["header"], t["bets"][0]
            return f"{e(h['matchup'])}, {e(h['kickoff_et'])}, {e(h['broadcast'])}. {e(t['preview'])} Our pick is <b>{e(b['pick_label'])}</b> ({e(pct(b['model_edge_pct']))} edge). {e(b['my_line']) + '.' if b.get('my_line') else ''}"
        o = t["off"]
        return f"{e(o['reason'])}. Record {e(o['record'])}. {e(o['last'])}. Next: {e(o['next'])}."

    def bets(t):
        """Every bet for a team that plays today. A same-game parlay shows its legs and never a combined price."""
        h, out = t["header"], [f"{e(t['header']['matchup'])}, {e(t['header']['kickoff_et'])}, {e(t['header']['broadcast'])}. {e(t['preview'])}"]
        for b in t["bets"]:
            if "sgp_label" in b:
                body = "".join(f"<br>{e(x['pick'])}" + (f", {e(fmt_odds(x['price']))} at {e(x['book'])}{'. ' + e(x['my_line']) if x.get('my_line') else ''}" if x.get("price") is not None else " (Pending Book Release)") for x in b["legs"]) + f'<br><span style="color:{WARN};">{e(b["sgp_label"])}</span>'
            else:
                body = f"<br><b>{e(b['pick_label'])}</b><br>{e(b['best_line'])} at {e(b['best_book'])}. {e(b['my_line']) + '. ' if b.get('my_line') else ''}Model edge {e(pct(b['model_edge_pct']))}"
            tag = f' <span style="color:{WARN};">({e(", ".join(b["tags"]))})</span>' if b.get("tags") else ""
            out.append(f'<span style="color:{MUTE};">{e(b["kind"])}</span>{tag}{body}')
        return "".join(map(para, out + [f"<b>Watch out:</b> {e(t['correlation_note'])}"] if t.get("correlation_note") else out))

    today = m.get("game_day", [])
    order = sorted(TEAMS, key=lambda t: t["short"] not in today)  # stable: teams that play today come first
    tab = lambda t: sec(t["short"], bets(d[t["tab"]]) if t["short"] in today and d[t["tab"]]["playing"] else para(call(d[t["tab"]])))
    first, rest = ("".join(tab(t) for t in order if (t["short"] in today) == x) for x in (True, False))
    sc = d["scorecard"]["total"]
    ytd = (f"Season so far: {record(sc)}, {sc['units']:+.2f} units, average closing line value {pct(sc['clv']) if sc['clv'] is not None else 'N/A'}." if sc["graded"] else sc["note"])
    notes = (["SAMPLE DATA. Every line, pick, stat, result and player in this email is made up to show the layout."] if d["sample"] else []) + m["notices"]
    title = ("SAMPLE: " if d["sample"] else "") + (f"{' and '.join(today)} game day" if today else "Saturday Football")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="light"><meta name="supported-color-schemes" content="light"><title>{title}</title></head>
<body bgcolor="#e9eeea" style="margin:0;padding:0;background-color:#e9eeea;color-scheme:light;"><div style="display:none;max-height:0;overflow:hidden;font-size:1px;line-height:1px;color:#e9eeea;">{e(m['preheader'])}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#e9eeea" style="background-color:#e9eeea;"><tr><td align="center" style="padding:20px 10px;">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" bgcolor="#ffffff" style="width:100%;max-width:600px;background-color:#ffffff;border:1px solid {LINE};">
<tr><td style="padding:26px 24px 6px;"><h1 style="{F}margin:0 0 4px;font-size:28px;line-height:34px;color:{INK};">{title}</h1><p style="{F}margin:0 0 14px;font-size:14px;line-height:20px;color:{MUTE};">{e(m['subtitle'])} Updated: {e(m['updated_label'])}</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{"".join(map(note, notes))}{para(e(m['email_snapshot']))}{para(e(ytd))}</table>
<table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr><td align="center" bgcolor="{TURF}" style="background-color:{TURF};padding:14px 26px;"><a href="{e(url)}" style="{F}font-size:17px;line-height:22px;font-weight:bold;color:#ffffff;text-decoration:none;">Open the full dashboard</a></td></tr></table><p style="{F}margin:8px 0 0;font-size:13px;line-height:19px;color:{MUTE};">The dashboard may update a little later than this email.</p></td></tr>
{first}
{sec("Top NFL plays", "".join(map(play, d["nfl"]["cards"])))}
{sec("Top college plays", "".join(map(play, d["cfb"]["cards"])))}
{rest}
{sec("Late-week alerts", "".join(para("&bull; " + e(a)) for a in d["alerts"]))}
<tr><td style="padding:18px 24px 24px;"><p style="{F}margin:0;font-size:13px;line-height:19px;color:{MUTE};border-top:1px solid {LINE};padding-top:14px;">For entertainment with friends.</p></td></tr>
</table></td></tr></table></body></html>"""
