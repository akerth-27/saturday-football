"""email_body.html from dashboard_data.json: a short snapshot and one button that opens the dashboard. Tables and inline styles only."""
from __future__ import annotations
import html
from .config import TEAMS

F = "font-family:Arial,Helvetica,sans-serif;"
INK, MUTE, LINE, DARK, PAPER, BLUE, WARN, WARNBG = "#14181d", "#4a5560", "#d3d8dd", "#12161c", "#e9ebee", "#0b5bc4", "#6f4700", "#fdf0d5"
FIVE = (("#0074ee", 20), ("#fb4f14", 20), ("#c83803", 20), ("#2b7a2f", 20), ("#ba0c2f", 20))


def email(d: dict) -> str:
    """No picks or prices here: they live on the dashboard, and the email exists to open it."""
    e = lambda x: html.escape(str(x))
    m, url = d["meta"], d["meta"]["dashboard_url"] or "#"
    today = m.get("game_day", [])
    title = ("SAMPLE: " if d["sample"] else "") + (f"{' and '.join(today)} game day" if today else m.get("title", "Saturday Football"))
    sample = f'<p style="{F}margin:0 0 14px;padding:10px 14px;background-color:{WARNBG};border:1px solid {WARN};font-size:14px;line-height:20px;color:{WARN};">SAMPLE DATA. Everything on this dashboard is made up to show the layout.</p>' if d["sample"] else ""
    games = [d[t["tab"]]["header"] for t in TEAMS if t["short"] in today and d[t["tab"]]["playing"]]
    lead = "".join(f'<p style="{F}margin:0 0 12px;font-size:17px;line-height:25px;color:{INK};"><b>{e(h["matchup"])}</b><br>{e(h["kickoff_et"])}, {e(h["broadcast"])}</p>' for h in games)
    stripe = "".join(f'<td width="{w}%" height="8" bgcolor="{c}" style="background-color:{c};font-size:0;line-height:8px;">&nbsp;</td>' for c, w in FIVE)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="light"><meta name="supported-color-schemes" content="light"><title>{title}</title></head>
<body bgcolor="{PAPER}" style="margin:0;padding:0;background-color:{PAPER};color-scheme:light;"><div style="display:none;max-height:0;overflow:hidden;font-size:1px;line-height:1px;color:{PAPER};">{e(m['preheader'])}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{PAPER}" style="background-color:{PAPER};"><tr><td align="center" style="padding:20px 10px;">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" bgcolor="#ffffff" style="width:100%;max-width:600px;background-color:#ffffff;border:1px solid {LINE};">
<tr><td bgcolor="{DARK}" style="background-color:{DARK};padding:24px 24px 20px;"><h1 style="{F}margin:0 0 4px;font-size:30px;line-height:36px;font-style:italic;color:#ffffff;">{title}</h1><p style="{F}margin:0;font-size:14px;line-height:20px;color:#c5ccd3;">{e(m['subtitle'])} Updated: {e(m['updated_label'])}</p></td></tr>
<tr><td><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>{stripe}</tr></table></td></tr>
<tr><td style="padding:24px 24px 0;">{sample}{lead}<p style="{F}margin:0;font-size:17px;line-height:26px;color:{INK};">{e(m['email_snapshot'])}</p></td></tr>
<tr><td style="padding:24px 24px 0;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr><td align="center" bgcolor="{BLUE}" style="background-color:{BLUE};"><a href="{e(url)}" style="{F}display:block;padding:22px 16px;font-size:23px;line-height:28px;font-weight:bold;color:#ffffff;text-decoration:none;">Open the dashboard</a></td></tr></table></td></tr>
<tr><td align="center" style="{F}padding:12px 24px 10px;font-size:14px;line-height:20px;color:{MUTE};">All the picks, lines and parlays are there.</td></tr>
<tr><td style="padding:18px 24px 24px;"><p style="{F}margin:0;font-size:13px;line-height:19px;color:{MUTE};border-top:1px solid {LINE};padding-top:14px;">For entertainment purposes only.</p></td></tr>
</table></td></tr></table></body></html>"""
