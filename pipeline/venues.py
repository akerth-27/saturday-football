"""NFL home-stadium coordinates and roof types (nflverse team codes)."""
NFL = {
 "ARI": (33.5276, -112.2626, "retractable"), "ATL": (33.7554, -84.4009, "retractable"), "BAL": (39.2780, -76.6227, "open"), "BUF": (42.7738, -78.7870, "open"),
 "CAR": (35.2258, -80.8528, "open"), "CHI": (41.8623, -87.6167, "open"), "CIN": (39.0955, -84.5161, "open"), "CLE": (41.5061, -81.6995, "open"),
 "DAL": (32.7473, -97.0945, "retractable"), "DEN": (39.7439, -105.0201, "open"), "DET": (42.3400, -83.0456, "dome"), "GB": (44.5013, -88.0622, "open"),
 "HOU": (29.6847, -95.4107, "retractable"), "IND": (39.7601, -86.1639, "retractable"), "JAX": (30.3239, -81.6373, "open"), "KC": (39.0489, -94.4839, "open"),
 "LA": (33.9535, -118.3392, "dome"), "LAC": (33.9535, -118.3392, "dome"), "LV": (36.0909, -115.1833, "dome"), "MIA": (25.9580, -80.2389, "open"),
 "MIN": (44.9736, -93.2575, "dome"), "NE": (42.0909, -71.2643, "open"), "NO": (29.9511, -90.0812, "dome"), "NYG": (40.8135, -74.0745, "open"),
 "NYJ": (40.8135, -74.0745, "open"), "PHI": (39.9008, -75.1675, "open"), "PIT": (40.4468, -80.0158, "open"), "SEA": (47.5952, -122.3316, "open"),
 "SF": (37.4030, -121.9700, "open"), "TB": (27.9759, -82.5033, "open"), "TEN": (36.1665, -86.7713, "open"), "WAS": (38.9076, -76.8645, "open"),
}
ESPN_TO_NFLVERSE = {"LAR": "LA", "WSH": "WAS"}


# Hours behind Eastern time. Arizona keeps standard time all year, so it is two behind in winter and three in summer.
TZ_BEHIND = {**dict.fromkeys("CHI DAL GB HOU KC MIN NO TEN".split(), 1), **dict.fromkeys("DEN ARI".split(), 2), **dict.fromkeys("LA LAC LV SEA SF".split(), 3)}
# Retractable roofs that host college or neutral-site games. ESPN lists some of them as plain indoor.
RETRACTABLE = {"State Farm Stadium", "AT&T Stadium", "NRG Stadium", "Reliant Stadium", "Mercedes-Benz Stadium", "Lucas Oil Stadium"}


def haversine(la1, lo1, la2, lo2) -> int:
    from math import asin, cos, radians, sin, sqrt
    la1, lo1, la2, lo2 = map(radians, (la1, lo1, la2, lo2))
    return round(3959 * 2 * asin(sqrt(sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2)))


def zones_east(away: str, home: str) -> int:
    """Time zones the road team crosses going east (negative going west)."""
    return TZ_BEHIND.get(away, 0) - TZ_BEHIND.get(home, 0)


def miles(a: str, b: str) -> int:
    return haversine(*NFL[a][:2], *NFL[b][:2])
