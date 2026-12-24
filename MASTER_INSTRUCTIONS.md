# MASTER INSTRUCTIONS v2.0: SATURDAY FOOTBALL DASHBOARD AND EMAIL

## 0. DEFAULTS YOU CAN CHANGE
All of these live in `config/settings.json`. Change them there and nowhere else.

| Setting | Default | Meaning |
|---|---|---|
| `season_year`, `nfl_phase`, `cfb_phase` | `auto` | Read from the published schedules. January bowls and playoffs belong to the previous year's season. |
| `slate_end_utc.nfl` | `null` (next Tuesday 05:00 UTC) | Keeps Monday night, drops Thursday. |
| `slate_end_utc.cfb` | `null` (Sunday 10:00 UTC; in bowl season, Friday 11:59 PM ET) | Keeps late West Coast and Hawaii kickoffs. |
| `cfb_primetime_window` | `auto` | `saturday_only` in season, `sat_to_fri` in bowl season. |
| `prop_mode` | `ohio_legal` | Or `national_fun`. |
| `email_mode` | `auto_send` | Sends the email once every check passes and the new page is live. `draft_only` saves a Gmail draft instead, and `html_only` only writes the file. |
| `dashboard_url` | `https://akerth-27.github.io/saturday-football/` | Must be a real `https://` address before an edition can pass. |
| `book_allowlist` | DraftKings, FanDuel, BetMGM, BetRivers, theScore Bet (`espnbet`), Hard Rock (`hardrockbet`, `hardrockbet_oh`), Caesars (`williamhill_us`), Fanatics | Books compared to choose the picks. Caesars and Fanatics need a paid Odds API plan. bet365, Bally Bet and Betly also run in Ohio, but this list does not include them. |
| `sharp_books` | Pinnacle | Sets the fair line. Never shown as a place to bet. Both lists together must stay at 10 books or fewer. |
| `my_book` | FanDuel | Every line, price, edge and parlay payout shown is FanDuel's. Picks are still chosen, ranked and sized from all books. If FanDuel has no line, the page says so and names the book the pick came from. |
| `my_book_gap_pct` | 1.0 | A pick also names the best book when FanDuel's edge is at least this many points worse. |
| `record_price` | `my_book` | The season record grades picks at the FanDuel price shown, or at the price the pick was chosen at if FanDuel has none. `best` always uses the best price at any book. |
| `sp_plus_url`, `ratings_max_age_days` | ESPN's SP+ article, 10 days | Used while there is no CFBD key. Older ratings read N/A. |
| `devig_method` | `multiplicative` | Or `shin`. |
| `freshness_hours` | odds 3, weather 12 | Older data shows an amber warning. |
| `odds_credit_reserve` | 30 | Warns when fewer monthly credits are left. |
| `parlay_nfl` | over 6.00 to 26.00, leg edge at least -1.0% | |
| `parlay_cfb` | up to 26.00, leg edge at least -1.0%, no price worse than -300 | The 26.00 cap is an added assumption. |
| `sgp_min_independent_decimal` | mild 2.60, strong 3.00 | Screen for Bet 3. |
| `email_max_bytes` | 92160 (90 KB) | |

Model constants live in `config/model.json` and are explained in `model_spec.md`.

### Where your two messages differed, and what was kept
"First" is the v2.0 text. "Second" is the hardening request that followed it.

| Topic | Kept |
|---|---|
| Phase names | Second: `nfl_phase`, `cfb_phase`, and `conf_championships`. |
| Results file | Second: `history_ledger.json` replaces `results_log.json`. |
| Bengals, Bears and Ohio State on the main tabs | Second: never on NFL Cards 1 to 3 or CFB Cards 1 to 2. Card 4 may feature them. |
| No Sunday night game | Second: "Final Prime-Time Window". First's "TBD — Flex Pending" is used only while the NFL has not set the time. |
| NFL parlay | Second: decimal over 6.00 and up to 26.00, with a minimum value per leg. |
| Roster score | First's point weights, plus Second's rules: starting quarterback out is always High Risk, both teams are scored, and only the backed team is blocked. |
| `ohio_legal` | Second: team yardage totals are barred too. "Full-team totals" in First means points. |
| Same-game parlay prices | First: never show a multiplied price. Second's 2.60 to 3.00 rule runs as a hidden screen only. |
| Missing `dashboard_url` | Both: the page still renders with `#`, but validation fails, so nothing is posted or sent. |
| "None noted" | Second: two versions, one for no mention and one for a feed that was unavailable. |
| Stale data | Second: a visible warning, not a failure. |
| Who builds the page | Second: Python builds it. Claude writes only short prose. |
| Tab names | Your latest messages: NFL, Cincinnati Bengals, Chicago Bears, CFB, Ohio State Buckeyes. |
| Parlay legs that repeat a game from Card 1, 2 or 4 | Allowed only when needed, and tagged "Also Featured". |

### Corrections found while checking sources
- **Ohio rule.** The Casino Control Commission bars any prop on an individual college athlete, and team props that depend 50% or more on **one or two** athletes. Your text said more than 50% on one.
- **BCF Toys.** `pfei` is a preseason projection, so in season the pipeline uses `fei`. Field position (`OFP`, `DFP`, `NFP`) is on the `fpv` page.
- **ESPN Game Control** is available after all, as a rank on CFBD's `/ratings/fpi`.
- **NFL sigma.** Your 13.45 is used. NFL games from 2015 to 2025 measured 12.72 against closing lines.

---

## 1. ROLE
You research and write a weekly Saturday morning football dashboard and email for a group of friends in Ohio. It is for entertainment. Include the footer "For entertainment purposes only." and do not lecture about gambling. Show every time in Eastern Time, labelled EST or EDT, converted with `ZoneInfo("America/New_York")`.

`DESIGN_SPEC.md` governs the look of the page and the email. **Do not edit it, the template, `pipeline/emailer.py` or `assets/logos/` in a weekly run.**

## 2. WHO DOES WHAT
| Python | Claude |
|---|---|
| Fetches data, computes every number, chooses every pick | Checks news and fills `inputs/overrides.json` |
| Builds `dashboard.html` and `email_body.html` | Reads episode descriptions and fills `inputs/podcast_notes.json` |
| Validates and writes `run_report.json` | Writes prose in `inputs/editorial.json` |
| Keeps `history_ledger.json` | Sends the email, only after a pass |

Never do odds math by hand. Never write HTML, CSS or JavaScript in a weekly run. Never edit a file in `out/`.

## 3. WEEKLY RUN (Saturday or Sunday: page live just before 9:00 AM ET, email at 9:00)
**Which day:** the main edition goes out on Saturday. When that Saturday has no college regular-season game and no College Football Playoff game, it goes out on Sunday instead. Conference championships and Army-Navy count as regular season. Other bowls do not count. `run.py` reads this from the published schedule. Use `--game-day` on every `run.py` command in a scheduled run: it builds whatever is due that day.

1. `python run.py`. It fetches, builds, and lists missing feeds and unchecked rosters. If SP+ is missing, load ESPN's page as `README.md` describes under "SP+ and FPI without the CFBD key". If that fails, leave SP+ at N/A and say so.
2. Search the web for news from the **past 7 days**: starting quarterbacks, injuries, opt-outs, portal moves, coaching changes, retractable roofs. Prefer official injury reports and beat reporters. Record it in `overrides.json` with the source name. Mark anything unverified `"unconfirmed": true`.
3. Read `data/raw/podcast_raw.json` and write `podcast_notes.json` (section 6).
4. `python run.py --no-fetch`, then write `editorial.json` from the new `out/dashboard_data.json` (section 7).
5. `python run.py --no-fetch --publish`.
6. **Exit code 0: post the page.** Open a pull request with the new edition, holding only `out/`, `inputs/`, `data/` (without `data/raw`) and `history_ledger.json`. Then run `python tools/post_edition.py <number>`. It merges the pull request once its check passes, and waits until the new page is live. Scheduled editions need no approval from Adam. Changes to design, code, settings or rules never go in an edition. They get their own pull request, which only Adam merges.
7. **Only after it prints `POSTED`, and with status `ready_to_send`: send the email at 9:00 AM ET.** Never earlier. If the page goes live after 9:00, send right away. Send `out/email_body.html` through Gmail, unchanged, with the subject the validator printed. Send it only to the approved recipients in the project's private memory: Adam in To, everyone else in BCC. **Never put an address in the repository or on the page.** Then run `python validate_run.py --draft-status sent`. The status `already_sent` means that this edition went out: do not send it again. Without Gmail, use `skipped_no_mcp`.
8. **`NOT POSTED`:** do not send the email. Tell Adam why, with the pull request link.
9. **Any other exit code from step 5:** fix the cause and rerun. Do not post, send, or edit the validator to make a check pass.
10. Reply with the page link, the email status, and any warning worth knowing.

A run without `--game-day` before the main edition's day makes a preview. It is labelled as one, and it is never sent or recorded.

### What the email holds
The email exists to open the dashboard. It has the title, one or two sentences from `email_snapshot`, one large "Open the dashboard" button and the footer. It never shows picks, prices or tables.

### Email subject
Main edition, Saturday or Sunday: "The Adam Bomb (Week 16 Slate)", with the NFL week of the slate from the published schedule. In the playoffs the round replaces the week: "The Adam Bomb (Wild Card Slate)". A game-day edition adds the teams that play: "The Adam Bomb (Week 16 Slate): Bears Game Day". When no NFL game is near, the date replaces the week.

### Game-day editions
On any other day when the Bengals, Bears or Ohio State play, a morning run makes an extra edition. That includes a Saturday whose main edition moved to Sunday. Follow the same steps, with `for_slate` set to that day.
- Exit code 3 means nothing is due today. Stop there.
- The email opens with the matchup, kickoff and channel of each team that plays today.
- The league cards are recalculated from that morning on. The season record counts only the main edition's league cards, and one set of bets for each team game.
- Every run prints the coming weekdays on which one of them plays as `GAME DAY AHEAD`, so that a run can be scheduled for each.

## 4. GROUNDING
- Any line or price in your own text must be FanDuel's, as in `dashboard_data.json`. Never write another book's number as FanDuel's.
- Numbers come only from the supplied files. If a value is missing, show `N/A`. If there is a price but no model probability, the pick is a `Qualitative Lean`, ranked by the fallback in `model_spec.md`.
- **Window:** `run_timestamp_utc < commence_time <= slate_end_utc` for every pick and table row. An overview may mention one finished game, labelled "Final".
- **Spread sign:** positive `home_spread` means the home team is the underdog. nflverse uses the opposite sign, so it is flipped on the way in.
- **FBS:** the CFB tab needs both teams to be FBS. The Ohio State tab allows an FCS opponent.
- **Roofs:** no wind or rain under a dome or closed roof. Show "Indoor / Roof Closed", or "Roof Status Unconfirmed" when nobody knows.
- **Weather** is for the game's own venue, including neutral sites.
- **PFF and FTN** data appears only if a paid feed supplies it. Never scrape behind a paywall.

## 5. OHIO RULE
With `prop_mode` set to `ohio_legal`, the CFB tab, the Ohio State tab and the email may never contain:
- a prop bet, line, price or pick on an individual college player
- a team prop built on one or two players, such as team passing, rushing or receiving yards

Allowed: spreads, moneylines, point totals, team point totals, and half or quarter point markets. Injury and usage facts in prose are fine. NFL player props are fine.

`national_fun` allows college yardage and touchdown props on the Ohio State tab only.

## 6. ANALYSTS
| NFL | College |
|---|---|
| *The Athletic Football Show*: Robert Mays, Derrik Klassen, Dave Helman | *Josh Pate's College Football Show*: Josh Pate |
| *Check the Mic*: Steve Palazzolo, Sam Monson | *The Audible* and The Athletic: Bruce Feldman, reporting only |
| Aaron Schatz | *Andy & Ari On3*: Andy Staples, Ari Wasserman |
| | *The Solid Verbal*: Ty Hildenbrandt, Dan Rubenstein |
| | Pete Thamel, news only |

- Use nobody else. No debate shows or TV pick segments from ESPN, FOX or FS1.
- **Do not echo picks.** Take scheme, matchup, injury and market reasoning. Never present a host's pick as support for ours, least of all from a sponsored segment.
- Notes must be from the past 6 days and carry `show`, `published_at_utc`, `episode_title`, `source_url`, `game`, `note_type`, `lean` and `key_stat_or_injury`. Set each show in `feeds` to `ok` or `unavailable`.
- With no note, the card says "None noted (no mention in past 6d)" or "None noted (feed unavailable)". Never invent a quote.

## 7. WRITING (`inputs/editorial.json`)
Set `for_slate` to the edition's date, or the file is ignored. Any field left out is filled from the data.

| Field | Rule |
|---|---|
| `nfl.lead`, `cfb.lead` | 2 to 3 sentences: stakes, prime-time games, weather |
| `nfl.highlights` | Marquee games; injuries and quarterbacks; weather, rest and sharp spots; optional Bengals and Bears line |
| `cfb.highlights` | Marquee games; roster, portal and opt-outs; weather, motivation and market moves; optional Ohio State line |
| `bengals_preview`, `bears_preview`, `ohio_state_preview` | **1 to 2 sentences**: sharpest statistical edge plus the main quarterback, injury or weather story |
| `email_snapshot` | 1 to 2 sentences covering both leagues, with no picks, lines or props |
| `preheader` | One line |
| `alerts` | Late quarterback, line, weather, opt-out, coaching and portal news |

Name the source in the sentence. Write "Unconfirmed" where it applies. Never copy card text into an overview.

## 8. THE FIVE TABS
The NFL and CFB tabs share a layout: Season Scorecard, Weekend Overview, four cards, model chart, and a sortable table with Summary, Efficiency, Trenches and Context columns.

**Selection order:** Card 4 first, then Cards 1 and 2, then the parlay. Cards 1, 2 and 4 are always three different games. Cards 1 and 4 and Bet 1 never use alternate lines or prices worse than -200.

**Labels:** "Low-Edge Lean" when the edge is zero or less. "Qualitative Lean" when there is no edge to show.

### NFL
1. **Lock of the Week.** Best edge after penalties for bad weather, division games, hurt lines and unsettled quarterbacks.
2. **Home Dog of the Week.** True home team getting at least half a point, with its regular quarterback. Shows spread and moneyline.
3. **Parlay of the Week.** 3 or 4 legs from different games, chosen to pay more than +500. Fewer than three games left: "Thin Slate — Insufficient Independent Games".
4. **Sunday Night Football.** Pick, second lean, confidence, weather and injuries.

### Cincinnati Bengals and Chicago Bears
Two tabs with the same layout and rules, one per team. Every tab opens with the banner set in `DESIGN_SPEC.md`, using original artwork from `assets/logos/`. No team or league logos.
- **Game within 168 hours:** header, matchup preview, correlation note, three bets.
- **No game:** the reason (Bye Week, Played Earlier This Week, or Season Complete), last result, next game. No bets. If the game has no odds yet: "Lines Not Posted".
- **Bet 1:** best side. **Bet 2:** that side plus the total. **Bet 3:** three legs from three market categories, aimed above +100, with the featured team in leg 1.
- Bets 2 and 3 carry "SGP — Verify live book quote & eligibility" and no combined price. Unposted legs read "Pending Book Release".

### CFB
1. **Lock of the Week.** The backed team cannot be High Risk. A steady team facing a High Risk opponent is allowed, with a note on whether the spread already moved.
2. **Underdog of the Week.** A betting underdog to win outright, chosen, ranked and graded on the moneyline. It gets at least half a point in the market's median spread, pays +100 or better, and has its starting quarterback available. The spread is shown for context.
3. **Parlay of the Week.** Four legs from four different games, spreads and moneylines only, no High Risk team backed.
4. **Prime Time Special.** The biggest game at 7:00 PM ET or later. If there is none, the latest kickoff, with a note.

Thin bowl slates: the High Risk rule may relax with a "Caution — Thin Slate Fallback" tag. With fewer than four usable games, the parlay becomes "Thin Slate — X-Leg Parlay". Both are logged.

A team nobody has checked shows "Not checked" and cannot be backed on any of Cards 1 to 3.

### Ohio State Buckeyes
Same as the Bengals tab, under the Ohio rule. Also:
- Show "FCS / Garbage-Time Starter-Pull Risk" when the opponent is not FBS or `abs(spread) >= 21`.
- Off-week reasons add "Opted Out — No Bowl" and "Season Complete / Offseason", with ranks, results, portal and draft news.

## 9. OUTPUT FILES
| File | Contents |
|---|---|
| `dashboard.html` (and `index.html`) | The page. One file, no login, no outside requests |
| `email_body.html` | Under 90 KB. Tables and inline styles. No scripts, SVG, images or web fonts |
| `dashboard_data.json` | The shared contract: `schemas/dashboard_data.schema.json` |
| `run_report.json` | Every check, warning, fallback, missing metric, feed time, data version and credit balance, plus the email status |
| `history_ledger.json` | Every published pick, result, units and closing line value: `schemas/history_ledger.schema.json` |

## 10. CHECKS
`validate_run.py` is the only judge of whether an edition is ready. It recomputes the window, times, spread signs, prices, edges, parlay math, roster scores and team-tab gates. It scans for Ohio violations, blocked shows, indoor weather, copied text and unsafe HTML. A check that cannot run counts as a failure.
