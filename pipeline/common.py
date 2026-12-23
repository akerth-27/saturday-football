"""Odds math, probability and time helpers. No I/O."""
from __future__ import annotations
import math
from datetime import datetime, timezone
from statistics import NormalDist
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
# Teams with their own tab. {team key: (data key, full name, league)}
TEAM_TABS = {"CIN": ("bengals", "Cincinnati Bengals", "nfl"), "CHI": ("bears", "Chicago Bears", "nfl"), "Ohio State": ("ohio_state", "Ohio State Buckeyes", "cfb")}
NFL_TABS = {k: v for k, v in TEAM_TABS.items() if v[2] == "nfl"}
_N = NormalDist()


def parse_utc(s: str) -> datetime:
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def et_label(s: str) -> str:
    d = parse_utc(s).astimezone(ET)
    return f"{d:%a, %b} {d.day}, {d.hour % 12 or 12}:{d:%M} {d:%p} {d:%Z}"


def updated_label(s: str) -> str:
    d = parse_utc(s).astimezone(ET)
    return f"{d:%a, %b} {d.day}, {d.year} — {d.hour % 12 or 12}:{d:%M} {d:%p} {d:%Z}"


def decimal(american: int) -> float:
    return 1 + american / 100 if american > 0 else 1 + 100 / abs(american)


def american(dec: float) -> int:
    return round((dec - 1) * 100) if dec >= 2 else round(-100 / (dec - 1))


def implied(american_odds: int) -> float:
    return 1 / decimal(american_odds)


def parlay(odds: list[int]) -> dict:
    """Exact combined price for INDEPENDENT (cross-game) legs only."""
    d = math.prod(decimal(o) for o in odds)
    return {"decimal": round(d, 4), "american": american(d), "implied": round(1 / d, 4)}


def cdf(x: float) -> float:
    return _N.cdf(x)


def quantile(p: float) -> float:
    return _N.inv_cdf(min(max(p, 1e-6), 1 - 1e-6))


def shifted(p: float, shift_sd: float) -> float:
    """Move a fair probability by a model shift expressed in standard deviations."""
    return _N.cdf(quantile(p) + shift_sd)


def fmt_odds(o: int | None) -> str:
    return "N/A" if o is None else f"{o:+d}"


def fmt_pt(p: float) -> str:
    return "PK" if p == 0 else f"{p:+g}"
