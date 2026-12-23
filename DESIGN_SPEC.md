# DESIGN_SPEC.md: Saturday Football, five retro worlds

**Status: LOCKED by Adam, 2026-12-23.** It takes effect when Adam approves the preview and merges it. The CFB tab was redesigned the same day at his request (section 5a).

## 1. Scope
- This file governs the look of `dashboard.html` and `email_body.html`. It replaces the earlier Bengals, Bears and Ohio State styling wherever they differ.
- **Looks only.** Picks, odds math, the Ohio rule, the 7-day (168-hour) team game window and every check stay the same.
- Editions keep the current look until Adam approves a preview of this one and merges it.
- Weekly runs never edit the template, the artwork or this file.

**Decisions behind it:** landmark art stays, dimmed, behind the emblem. Green on Ohio State stays small. Hard shadows go on key pieces only. Speed cuts go on titles and stamps. The email has a dark header and a light body. No trademarked logos.

## 2. Shared rules
1. The page is always dark. There is no light version.
2. All five tabs share one skeleton: same card positions, type sizes, badges and drawers. Only color, artwork, stripe and micro-headers change, through `data-theme` = `nfl`, `bengals`, `bears`, `cfb` or `osu`.
3. Each tab gets **one banner, one divider and one badge style**. Anything beyond that is left out.
4. Order on every tab: tab bar, notices, banner, stripe divider, then the existing content.
5. Retro grammar:
   - **Slant:** 8 degrees, on display headers, stamps and meter bars. Never on body text, odds or tables.
   - **Hard shadow:** 4 px right, 4 px down, no blur, in `--shadow-retro`. Only on the banner title, pick stamps and the top pick card (Card 1 on league tabs, Bet 1 on team tabs).
   - **Speed cuts:** three thin horizontal slices, only through tab titles and pick stamps, and never through a number.
   - **Corners:** one clipped corner, 10 px, on stamps and cards.

## 3. Color tokens

| Token | NFL | Bengals | Bears | CFB | Ohio State |
|---|---|---|---|---|---|
| `--bg` | `#001D3C` | `#0B0B0C` | `#0B162A` | `#1B6134` | `#141618` |
| `--surface` | `#0A192F` | `#141416` | `#111E36` | `#14502A` | `#212325` |
| `--surface-2` | `#102442` | `#1A1715` | `#182946` | `#1B6134` | `#212325` |
| `--ink` | `#FFFFFF` | `#FFFFFF` | `#FFFFFF` | `#FFFFFF` | `#FFFFFF` |
| `--mute` | `#C5CCD3` | `#C5CCD3` | `#C5CCD3` | `#ECF6E6` | `#C5CCD3` |
| `--accent` | `#0074EE` | `#FB4F14` | `#B8BDC2` | `#FFFFFF` | `#BA0C2F` |
| `--accent-text` | `#4DA3FF` | `#FB4F14` | `#B8BDC2` | `#FFFFFF` | `#FF6B7F` |
| `--secondary` | `#003369` | `#FFFFFF` | `#FFFFFF` | `#2E8B34` | `#A7B1B7` |
| `--shadow-retro` | `#A5ACAF` | `#8A2B0A` | `#5A6573` | `#0B3318` | `#4A4F54` |
| `--leaf-or-pop` | `#D50A0A` | `#D97724` | `#C83803` | `#FF7A1A` | `#10A352` |
| `--pop-text` | `#FF6B63` | `#D97724` | `#FF7A45` | `#FFAB66` | `#2FBF6B` |
| `--stripe` | red, white, `#003369` | orange, black, white | navy, orange, white, orange, navy | white, first-down yellow, white | scarlet, white, black, white, scarlet |

- **Fills and borders use `--accent` and `--leaf-or-pop`. Text uses `--accent-text` and `--pop-text`.** The brand shades of NFL blue and red, Bears orange, and Ohio State scarlet are too dark for small text on their panels.
- Small text needs at least 4.5:1 contrast. Meter bars and icons that carry meaning need at least 3:1.
- Text on a `#FB4F14` fill is black, and dark green on a white CFB stamp. Text on a `#0074EE` fill must be large and bold; for small text use a `#0B5FCC` fill.
- Texture sits behind cards at 5 to 12% opacity, never directly under text without a card between.
- **Bears must not read as Bengals:** navy and steel lead. Burnt orange appears only in the stripe, on `LOCK` card borders and at the meter's peak.
- **Ohio State green** appears only on the leaf in the banner emblem, the leaf pips and the shared green badges.

## 4. Type

| Use | Font | Fallback |
|---|---|---|
| Titles and stamps | Barlow Condensed 800 Italic | Impact, Arial Narrow, sans-serif |
| Varsity tags, Bears and CFB only | Graduate | Rockwell, Georgia, serif |
| Body, odds, tables | Barlow 400 and 600 | Arial, sans-serif |

- Fonts are open-licensed and embedded in the page. Keep each license file beside the fonts.
- All numbers use tabular figures.
- Body text is at least 15 px. Pick lines are at least 22 px.

## 5. Banners
Layers, back to front: `--bg`, landmark art at reduced strength, one stripe track, emblem, title, caption.

| Tab | Landmark art | Emblem | Title line |
|---|---|---|---|
| NFL | Night game in a packed stadium: light banks, a flaming kick through the uprights, and a red helmet and a blue helmet colliding in a burst. Modern pro shells with a crown slot, a large ear vent, a jaw flap and an open-cage mask clipped at brow and jaw. No maker, league or team marks | A flaming football breaking out of a chrome hexagon | PRIME-TIME SPOTLIGHT |
| Cincinnati Bengals | Roebling Suspension Bridge: two stone towers with arched portals and domed turrets, fanned cables and a deck truss over the river. Downtown Cincinnati behind it, with the Great American Tower's tiara | "CIN" block cut by tiger stripes | WELCOME TO THE JUNGLE |
| Chicago Bears | Chicago skyline, not Soldier Field: Willis Tower and the Hancock Center in orange on the right, blue downtown towers behind | Varsity "CHI" block with four city-flag stars | MONSTERS OF THE MIDWAY |
| CFB | Campus Saturday scene | Leather football over crossed pennants, with a "CFB" ribbon | SATURDAY ON CAMPUS |
| Ohio State Buckeyes | Ohio Stadium rotunda: coffered half dome, three tall arched doors and stepped pylons, with the horseshoe wall running left. No Block O | A buckeye leaf inside a 3D cutout of the state of Ohio: scarlet edge, white face, scarlet speed stripes in the south, gray sides | DEFEND THE 'SHOE |

- The caption comes from the data and follows the game's own venue. With no game, it shows the off-week reason.
- Height: 204 px on desktop, 148 px on phones.
- The NFL scene is shown at full strength with no stripe track. At 900 px and below it sits in its own 128 px strip under the text.
- "DEFEND THE 'SHOE" is for home games. Elsewhere, and with no game, the title is "BUCKEYE SATURDAY".

## 5a. CFB: 2000s college game menu on a football field
The mood is the menu screens of early and mid 2000s college football video games, and a campus on a Saturday, in the colors of the field itself. No game logos, covers, screens or school marks, and no real school's stadium.
- **Field:** the page behind the cards is bright mown turf in two bands, `#36933B` and `#2E8534`, with white yard lines across it and hash marks down both edges. No text sits directly on it. The header, tabs and cards use deeper greens so that white text stays readable.
- **Yellow, `#FFDD33`,** is the first-down line: lit meter bars and small touches only. **Orange, `#FF7A1A`,** is the pylon: the `LOCK` card edge and the meter's peak. No gold and no brown panels.
- **Scene:** a brick stadium on a clear day with a full crowd, pennants, light towers, autumn trees, tents and a marked field. It is shown at full strength, not dimmed. A fade keeps it from sitting behind text.
- **White frame:** a 2 px chalk-and-silver border on every card and panel. Corners stay square.
- **Gloss:** stamps and the active table button are glossy white with dark green text. Lit meter bars are glossy too.
- **Divider:** a sideline ruler, white with a tick every few yards. No stripe track in this banner.
- **Layout:** the same as the NFL banner. 204 px high on desktop with the text in the left half. At 900 px and below the scene sits in its own 128 px strip under the text.

## 6. Artwork
Original artwork only. No team, league, conference, bowl or network logos, and no lookalikes. That rules out the leaping tiger, roaring bear, wishbone C, 25-star shield and 1987 striped O. Never draw mascots or animals.

| File in `assets/logos/` | Tab |
|---|---|
| `nfl_prime_time.svg` | NFL |
| `bengals_stripes.svg` | Cincinnati Bengals |
| `bears_midway.svg` | Chicago Bears |
| `cfb_campus.svg` | CFB |
| `osu_buckeye.svg` | Ohio State Buckeyes |

- 320×320 artboard, 24 px clear margin, transparent background, flat shapes.
- Shown at 120 px on desktop and 72 px on phones. Never cropped or stretched.
- Written into the page at build time, so `dashboard.html` stays one file with no outside requests.
- If a file is missing, show the tab's slanted name tag over its stripe. A missing emblem never blocks an edition.

## 7. Fire Meter
Five slanted bars driven by model edge. The number is always printed beside them, rounded to one decimal, such as `+4.2%`.

| Edge | Lit bars | Word |
|---|---|---|
| 0% or less | 0 | Low-Edge Lean |
| Above 0% to 2% | 1 | |
| Above 2% to 4% | 2 | |
| Above 4% to 6% | 3 | |
| Above 6% to 8% | 4 | |
| Above 8% | 5 | ON FIRE |
| No model number | Flat dashed gray line | N/A |

| Tab | Bars 1 to 3 | Bars 4 and 5 |
|---|---|---|
| NFL | `#4DA3FF` | `#FF6B63` |
| Cincinnati Bengals | `#D97724` | `#FB4F14` |
| Chicago Bears | `#B8BDC2` | `#FF7A45` |
| CFB | `#FFDD33` | `#FFAB66` |
| Ohio State Buckeyes | `#FF6B7F` | `#FFFFFF` |

- Unlit bars are `#8594A8` outlines, and `#B9D3B9` on CFB.
- Caption in the first drawer: "Shows model edge, not the chance of winning."
- The meter shows the edge at FanDuel's price. If FanDuel has no line, it shows N/A.
- Ohio State adds one leaf pip per lit bar, up to five, in `#2FBF6B`.

## 8. Badges
The same on every tab. Each has a word, and never relies on color alone.

| Badge | Style |
|---|---|
| `LOCK` | White fill, black text, star |
| `Stable` | `#3DDC84` fill, black text, check |
| `Moderate` | `#FFC145` fill, black text, dash |
| `High Risk` | `#C62828` fill, white text, triangle |
| `Low-Edge Lean`, `Qualitative Lean`, `Also Featured`, `FINAL` | Solid `#C5CCD3` outline |
| `N/A`, `Not checked`, `Pending Book Release`, `TBD — Flex Pending` | Dashed `#C5CCD3` outline |
| `Unconfirmed`, `Roof Status Unconfirmed`, `SGP — Verify live book quote & eligibility`, `FCS / Garbage-Time Starter-Pull Risk`, all `Thin Slate` tags, stale-data warnings | `#FFC145` outline and text |
| `Ohio-Legal Markets Only` | `#C5CCD3` outline. CFB and Ohio State tabs, when `prop_mode` is `ohio_legal` |

## 9. Voice
Micro-headers are fixed labels. The facts under them come only from the data. Every pick shows its biggest risk.

| Tab | Micro-headers |
|---|---|
| NFL | Prime-Time Spotlight, Tape & Trench, Lock Status |
| Cincinnati Bengals | Into the Jungle, Stripe Watch, Who Dey Playcard |
| Chicago Bears | Midway Trench Report, Bear Down Read, Bear Weather Check |
| CFB | Saturday on Campus, Tailgate Slate, Roster Stability Check, Under the Lights |
| Ohio State Buckeyes | Defend the 'Shoe, Buckeye Leaf Breakdown, Classic O Read |

## 10. Numbers and motion
- Spreads always carry `+` or `-`. Underdog picks show spread and moneyline. The college underdog is a moneyline pick, with the spread beside it.
- Parlay prices show decimal and American side by side. Same-game parlays never show a combined price.
- Kickoffs read `EST` or `EDT`, by date, in place of today's `ET`. The page builder and the validator must change together.
- Drawers open and close in 150 ms or less, with CSS only. No motion when the device asks for reduced motion. No looping animation.

## 11. Phones
- At 520 px and below, the tab bar is five equal buttons: `NFL`, `Bengals`, `Bears`, `CFB`, `OSU`. No sideways scrolling.
- Screen readers still hear the full names. Desktop shows the full names.
- Buttons are at least 44 px tall. The active one has a raised panel and a 4 px `--stripe` underline.
- Cards stack in one column. Nothing scrolls sideways at 360 px except the game table.

## 12. Email
600 px wide, tables and inline styles only, under 90 KB. No scripts, SVG, images or web fonts.

| Part | Color |
|---|---|
| Header | `#12161C` background, white text |
| Outer background | `#E9EBEE` |
| Body | `#FFFFFF` background, `#14181D` text, `#4A5560` secondary text |
| Button | `#12161C` background, white text |

Order:
1. Subject and hidden preview line
2. Dark header: title, date, five-color stripe
3. Snapshot, then season record
4. Dashboard button
5. NFL: red, blue and silver bar
6. Cincinnati Bengals: black and orange bar
7. Chicago Bears: navy, gray and burnt orange bar
8. CFB: turf green bar, with white breaks like yard lines
9. Ohio State Buckeyes: scarlet, white and gray bar with a green tip
10. Late-week alerts
11. Second dashboard button
12. "For entertainment purposes only."

- League sections show four picks. Team sections show the game line and Bet 1, or the off-week note.
- On game days, the teams playing move above NFL and show all three bets.
- Stripes are colored table cells, on the left edge and top of each section. If a mail app recolors them, every section still has its name in text.

## 13. Before it goes live
1. Every text and background pair in this file meets its contrast minimum.
2. Screenshots of all five tabs at 360, 768 and 1280 px, with a game and without one.
3. A missing emblem falls back cleanly.
4. The email is sent to Adam and checked in Gmail, in light and dark mode.
5. `validate_run.py` and the unit tests pass, with picks and numbers unchanged from the current look.
6. Adam approves the preview and merges it.
