# Model specification

Constants are in `config/model.json`, and settings are in `config/settings.json`. The code is in `pipeline/prob.py` and `pipeline/snapshot.py`.

**How good is it?** On past closing lines, when the model disagreed by two points or more:

| | Right side | Games |
|---|---|---|
| NFL spreads, 2022 to 2025 | 49.6% | 379 |
| NFL totals, 2022 to 2025 | 47.5% | 421 |
| College spreads, 2023 to 2025 | 53.5% | 820 |
| College totals, 2023 to 2025 | 53.3% | 1,006 |

Break-even at -110 is 52.4%. The NFL model has not beaten the closing line, so the market keeps most of the weight. These tests covered the play-by-play and Elo model, not the extra college ratings in section 3.

## 1. Odds
- Decimal: `d = 1 + A/100` if `A > 0`, else `1 + 100/|A|`.
- Break-even chance: `1/d`.
- **Edge: `model_edge_pct = 100 * (p - 1/d)`**, where `p` is the model's chance for that exact line.

## 2. Removing the vig
For a two-way price with implied chances `x` and `y`, and `s = x + y`:

- **Multiplicative (default):** `p = x / s`
- **Shin:** `z = (s-1)(D² - s) / (s(D² - 1))` with `D = x - y`, then `p = (sqrt(z² + 4(1-z)x²/s) - z) / (2(1-z))`

**Fair line:** Pinnacle for each market it quotes. Otherwise, the median across the allowlisted books. The shown price is always the best one at an allowlisted book, never Pinnacle's.

**Request cost:** `bookmakers=` with 10 books or fewer counts as one region. Three markets for two leagues cost 6 credits a run. The Bengals, Bears and Ohio State game calls cost one credit per market returned, up to 6, 6 and 7. That is at most 25 credits a run, against 500 free each month.

## 3. Ratings to margin and total
`EPA` is opponent-adjusted EPA per play: a ridge regression on offense, defense and home field, with recent games weighted more.

**NFL**
- `margin = 64.96 * (EPA_home - EPA_away) + 2.28 + quarterback adjustment`
- The quarterback adjustment is the projected starter's EPA per dropback minus his team's season average, times 34 dropbacks, capped at 7 points.

**College:** a weighted average of the parts that are available. Missing parts drop out and the weights rescale.

| Part | Points | Weight |
|---|---|---|
| EPA and Elo | `35.93 * EPA difference + 0.02446 * Elo difference + home` | 0.35 |
| SP+ | `difference + home` | 0.20 |
| FPI | `difference + home` | 0.15 |
| FEI | `11 * difference + home` (about 11 possessions) | 0.15 |
| CFBD CORE | `0.7 * difference + home` (rated per 100 plays) | 0.10 |
| SRS | `difference + home` | 0.05 |

Home field is 3.26 points, or 0 at a neutral site. **The weights are assumptions, not fitted values.**

**Totals:** `28.72 * (sum of all four EPA units) + 44.77` in the NFL, and `25.51 * (sum) + 53.04` in college. With eight or more games, the total model is centered on the slate's market median, so it ranks games instead of calling the whole board over or under. That offset is saved in `data/total_drift.json`. A slate with fewer games is too small to measure, so it uses the season's last saved offset, or 0 if there is none.

## 4. Blending with the market
`fair = market + (1 - w) * (raw model - market)`

| | w |
|---|---|
| NFL | 0.75 |
| College | 0.75 |
| College, `postseason_bowl_cfp` | 0.82 |

Bowl season trusts the ratings less, because they cannot see opt-outs. No points are added or removed for a roster score. Roster scores block picks instead.

## 5. Margin to cover chance
Each whole-number result `m` gets a normal weight, times a key-number factor, rescaled to 1:

`P(m) ∝ [Φ((m+0.5-μ)/σ) - Φ((m-0.5-μ)/σ)] * k(|m|)`

`cover = P(win) / (1 - P(push))`

| | σ margin | σ total |
|---|---|---|
| NFL | 13.45 (measured 12.72 for 2015 to 2025) | 13.2 |
| College | 16.5 | 15.9 |

**NFL key-number factors `k`:**

| 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0.12 | 0.84 | 0.86 | **2.82** | 0.89 | 0.87 | 1.40 | **1.81** | 0.92 | 0.38 | 1.11 | 0.52 | 0.48 | 0.56 | 1.49 |

They come from 3,028 games. All others, and all of college, use 1.

`μ` is solved so the curve reproduces the fair price at the posted line, then moved by the blend in section 4. A model that agrees with the market therefore never shows an edge.

Moneylines start from the no-vig price and move by the same shift: `Φ(Φ⁻¹(p) + shift/σ)`.

## 6. Ranking
`score = edge * stability` when the edge is positive, else the edge alone.

| Stability factor | Multiplier |
|---|---|
| Division game | 0.85 |
| High weather risk (20 mph wind, 35 mph gusts or 0.25 in of rain) | 0.70 |
| 3 or more offensive and defensive linemen out, per team | 0.85 |
| Quarterback listed on the injury report | 0.70 |
| Quarterback is not the season-long starter | 0.85 |
| College: backed team Moderate, or High Risk | 0.85, or 0.50 |

Confidence: High at 4 or more, Med at 1.5 or more, else Low. A Lock must also be at least 50% to win.

**No model number:** `model_edge_pct` is `"N/A"` and the pick is a "Qualitative Lean". Order by the average of the side's four largest unit rank gaps (offense rank against the opposing defense's rank). Teams tied on a stat share the better rank. Any pick with a real edge ranks above every pick without one.

## 7. Parlays
- `combined = product of the legs' decimal prices`
- `book_implied_prob = 1 / combined`, and `model_joint_prob = product of the legs' p`. They are always shown separately.
- Legs come from different games, so the multiplication is fair.
- **NFL:** 3 or 4 legs, `6.00 < combined <= 26.00`, each leg's edge at least -1.0%, prices from -200 to +200, and at most one under in bad weather.
- **College Underdog of the Week:** the moneyline with the best ranking value among teams getting at least 0.5 points in the median spread, at +100 or better.
- **College:** 4 legs, spreads and moneylines only, prices from -300 to +250, combined up to 26.00.
- The choice is the highest expected return among parlays that reuse the fewest games from other cards.

## 8. Same-game parlays: correlation haircut
Legs in one game move together, so a book pays less than the separate prices multiply to. That product is used only as a hidden screen. It is never shown, stored or called a price.

| Correlation | When | Product must reach |
|---|---|---|
| None (reference) | Legs that do not affect each other | 2.00 |
| Mild | Same-direction legs, such as a side and a rushing prop | 2.60 |
| Strong | Quarterback passing yards with receiving yards, or a team's side with its own team total | 3.00 |

If no combination reaches the target, the card says to skip it when the quote is +100 or worse.

**NFL player yardage legs.** The chance of an over comes from a bell curve around the player's average over the last 8 games, adjusted for the defense, then moved halfway to 50%. A player averaging under 10 yards is skipped, because most of those games end at or near zero. In 2026 games through Week 15, players averaging under 3 rushing yards beat a line equal to their average, rounded down to a half yard, 20% of the time, while the curve said 51%.

## 9. College roster score
| Event | Points |
|---|---|
| Starting quarterback out, opted out or transferring | 2, and **always High Risk** |
| Head coach gone | 2 (1 if a longtime coordinator on staff took over) |
| Offensive or defensive coordinator gone | 1 |
| Three or more other starters out | 1 |
| Backup quarterback also out | 1 |

0 is Stable, 1 is Moderate, 2 or more is High Risk. A team with no entry in `overrides.json` is "Not checked".

`backed_stability` and `opp_stability` are scored separately. For a total, the shakier roster counts as the backed team.

## 10. Closing line value and units
- One unit per priced pick. A win pays `d - 1`, a loss costs 1, a push is 0. A pushed parlay leg drops out.
- **CLV:** `100 * (p_close * d - 1)`, where `p_close` is the no-vig closing chance of our exact line and `d` is the price we took. Parlays show the average of their legs.
- NFL closing lines come from nflverse. College lines come from CFBD, which has no spread prices, so they are treated as even.
- Same-game parlays are listed but never graded in units, because no real price is recorded.

## 11. Metric, source and fallback
Fallback is `N/A` unless the table says otherwise. "PBP" means computed here from play-by-play: nflverse `play_by_play_{year}` for the NFL, cfbfastR `play_by_play_{year}` for college.

| Metric | NFL | College | Fallback |
|---|---|---|---|
| EPA per play, offense, defense, passing, rushing | PBP | PBP | N/A |
| Success rate, passing, rushing | PBP | PBP | CFBD `/stats/season/advanced` for overall success |
| Explosive plays (20+ yard pass; 10+ yard run NFL, 12+ college) | PBP | PBP | N/A |
| Line yards | PBP, custom | PBP, custom | CFBD `/stats/season/advanced` |
| Finishing drives (points per trip inside the 40) | PBP, custom | PBP, custom | CFBD `/stats/season/advanced` |
| Havoc rate | PBP, custom | PBP, custom | CFBD `/stats/season/advanced`; `/stats/game/havoc` is cached for cross-checks |
| Third downs, red-zone TD rate | PBP | PBP | N/A |
| Interceptions, fumbles, sacks | PBP | PBP | N/A |
| Pressure rate, both ways | PBP proxy: sacks plus quarterback hits | Not recorded | N/A |
| Turnover-worthy plays, all PFF grades | PFF only | PFF only | N/A, never scraped |
| FTN DVOA | FTN only | Does not apply | N/A, never scraped |
| SP+ | Does not apply | CFBD `/ratings/sp` | ESPN's SP+ article, loaded with `tools/import_sp_plus.py`, then N/A |
| Elo | Does not apply | CFBD `/ratings/elo` | Pregame Elo in the cfbfastR schedule |
| ESPN FPI | Not connected | CFBD `/ratings/fpi` | ESPN's own FPI feed, then N/A |
| SRS, CORE | Does not apply | CFBD `/ratings/srs`, `/ratings/core` | N/A |
| FEI, OFEI, DFEI, SFEI | Does not apply | `bcftoys.com/{year}-fei` | `{year}-pfei`, only before `fei` exists |
| Strength of schedule | PBP: average opponent EPA | PBP, plus `ELS`, `GLS`, `ALS` on `{year}-fei` | N/A |
| Strength of record | Not connected | `EWD`, `GWD`, `AWD` on `{year}-fei`; ESPN rank on CFBD `/ratings/fpi` | N/A |
| ESPN Game Control | Does not apply | CFBD `/ratings/fpi`, `resumeRanks.gameControl` | N/A |
| Playoff ranking | Does not apply | CFBD `/rankings?poll=cfp` | ESPN rank |
| Field position | PBP: average start | PBP, plus `OFP`, `DFP`, `NFP` on `{year}-fpv` | N/A |
| Special teams | PBP: EPA per play | `SFEI` | N/A |
| Returning production | Not connected | CFBD `/player/returning` | N/A |
| Quarterbacks and injuries | nflverse schedule, ESPN injury report | News search, into `overrides.json` | "Not checked" |
| Coaching, opt-outs, portal | News search | News search, into `overrides.json` | "Not checked" |
| Rest | nflverse schedule | cfbfastR schedule | N/A |
| Travel and time zones | Haversine from `pipeline/venues.py`; flag for a road team going 2 or more zones east to a kickoff before 2 PM ET | Haversine from CFBD `/teams/fbs` | N/A |
| Weather | Open-Meteo hourly, `fahrenheit`, `mph`, `inch`, `unixtime`, with `wind_gusts_10m` | Same | National Weather Service (US, about 6 days, no gusts or rain amount) |
| Odds | The Odds API `/odds` with `commenceTimeFrom` and `commenceTimeTo` | Same | No priced picks |
| Bengals, Bears and Ohio State markets | The Odds API `/events/{id}/odds` | Same | "Pending Book Release" |
| Opening line | First line this pipeline saw | CFBD `/lines` | First line seen |

`run_report.json` lists the publish date of every nflverse and cfbfastR file under `data_versions`.
