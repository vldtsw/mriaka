# Front end

A static, mobile-first, multi-page site in English. All logic and data stay in Python: the browser only draws.
The pipeline that produces the data is in [architecture.md](architecture.md).

**Where a fact lives.** A fact about one element (its size, colour, spacing, the rule of one function) is a comment
next to its code: the whole look in `src/mriaka/styles/design.css`, the markup in `src/mriaka/templates/*.j2`, the
browser scripts in `src/mriaka/static/*.js`, the values in `build.py`, `export*.py`, `charts.py` and `sun.py`. This
file keeps only what the code cannot show: rules across several files or pages, the reasons for a choice, and the
traps.

- [Pages](#pages): what each page shows, and the rules every page follows.
- [Design](#design): layout, colours, the design system and its scales.
- [Charts](#charts): ECharts options from Python, the custom ECharts build, the ⓘ cards.
- [PWA](#pwa): offline use, the service worker, the app icon.
- [Build](#build): export, Jinja, Tailwind.
- [Quality checks](#quality-checks): the phone check, Lighthouse.

## Pages

| Page | Content | Data |
|---|---|---|
| **Now** (`index.html`) | The weather now on its sky, today's min … max and the next rain; under it, over Kyiv's skyline, the next 12 hours from left to right (clouds, the sun or the moon, rain and snow falling only from the cloud of their hour, denser for a higher chance; the temperatures and times on the ground); Tomorrow (a tap opens today and the next 7 days as columns: the icon, the chance of rain or snow and a vertical bar from the lowest to the highest on the week's scale, with a dashed 0° line); the sun and the moon (a tap opens a 24-hour dial, the next rises and sets and the next full moon); details in 2 columns (a tap on one opens a card that explains its number) | `mart_now`, `mart_hourly`, `mart_daily` |
| **Months** | The 45-day outlook (EC46 + GEFS + GEM) with a strip that fades as the runs disagree; two small tables: weeks as a forecast bar over the normal, the next 6 months against SEAS5's own usual weather | `mart_extended*`, `mart_seasonal` |
| **History** | This day first: "On this day" for temperature (the station's records since 1856 as a scale, with the normal and today's forecast on it, and today among all the years as a dot plot) and its twin for rain and snow (the dry years, the record, a usual wet day and today on a scale, the wet years as dots on a log axis of mm), and the day's length over the year; then the climate: the observatory's last 12 months against the official normal, every year's mean with its 10-year mean, stripes of every year's temperature (since 1814) and rain (since 1881) on one axis of years, and the seasons of the first and the last 30 years with their hot and ice days; last the air: a heat map of the fine dust by month and hour | `mart_on_this_day`, `mart_station_daily`, `mart_rain_daily`, `mart_climate_yearly`, `mart_daily`, `mart_cgo_monthly`, `mart_cgo_yearly`, `mart_stripes_yearly`, `mart_cgo_seasonal`, `mart_air_month_hour` |
| **Sources** (`sources.html`), **How it works** (`how-it-works.html`) | Full credits and licences on one phone screen (one card, a row per provider); the pipeline in 5 steps, the enabled sources and their schedule (from `config.toml`), the rules of the mean | config |

The bottom menu has the three main pages; Sources and How it works are linked from the footer. A Map page is
planned.

**Not a 7 days page** (user, 2026-12-18): it had the days as columns, an hourly chart of the week and each day
against the normal, and its first two blocks showed the same temperatures twice (a day's bar and the dips of the
line). The days moved into Now's Tomorrow card (design canvas WN1 without its hour strip); the card no longer
shows tomorrow's hours, and the hourly chart and the week against the normal are gone (user's choice).

Rules that every page follows:

- **One screen** (user, 2026-12-05): Now and Sources fit one screen of the main phone, the owner's Pixel 7a
  (412×839 in Chrome, 412×915 as an app), by day and at night; Now also fits an iPhone 16 as an installed app
  (2026-12-10). The design is made for that phone; on others a page may scroll, but nothing may pass the right edge.
  A taller screen gives its free height to one block of the page frame (`.page-frame`: `flex-1`, capped by
  `max-h-*`), so there is never an empty band above the footer. One card of Now (Tomorrow, the sun
  card) is open at a time, and all of it is over the menu; only the details under it may need a scroll. `scripts/screens.py` checks all of it
  ([Quality checks](#quality-checks)).
- **Python computes, the browser draws.** Every text, rounding, threshold and position (a bar in %, a star, the
  hours curve, the night bands) comes from the export or `build.py`; a template only places it, and the data is
  inside the page. The one exception is `static/now.js`: it moves Now's sun card to the moment the page is opened
  (the sun, the moon, "Sunset in …", the background, the opened card's times and dial) and ends the rain line "from 16:00" when that hour begins, with the same rules as
  `build.sun_state`, `moon_state`, `sky_lines`, `sky_details` and `sky_state`. **A change to one of them needs the same change in `now.js`.** `scripts/screens.py` opens Now at the moment it was built for and fails when `now.js` changes the card's text or classes there.
- **One threshold, one place.** The wet hour (`wet_hour_mm`), the wet day and the normal period are dbt vars that the
  export reads from `dbt_project.yml`, so a page never says "0.1 mm" next to "dry"
  ([data-model.md](data-model.md#the-rules-of-the-mean)). The chance of rain or snow shows from 15 % (in the columns of the 7 days from 30 %) on every page
  (`export.PROBABILITY_MIN_PCT`); "near normal" is one rule (`export_common.NEAR_NORMAL_C`).
- **Compare what the page shows.** A colour or a badge is decided by the rounded value next to it (frost blue from a
  shown "−1°", "↑ 4°" between "0°" and "−4°"), so the two never disagree.
- **No number is typed into a template** (user, 2026-12-08): counts, model numbers, years and provider links come from
  `config.toml` and the data (`build.site_context`); the timings of How it works are measured by the run
  (`build.MEASURED`). Attribution is data: each `[providers.*]` in `config.toml` has `name`, `home`, `licence`,
  `licence_url`, `credit` and `short`.
- **One sentence per section**: how a number is made goes into the section's ⓘ card ([Charts](#charts)), not under
  the chart.

## Design

### Layout and text

- **Layout:** one column, a bottom menu, touch targets of at least 44 px, chart tooltips on tap, chart zoom with two
  fingers (no slider). No page transition: a tap on a tab changes the page at once.
- **A bigger screen shows the phone, bigger** (2026-12-05): the page is laid out at most as big as the Pixel 7a and
  drawn bigger with CSS `zoom` (an inline script in `base.html.j2` sets `--zoom` before the first paint). **Under the
  zoom, every measure in pixels must be divided by it:** `design.css` divides `100svh`, `static/charts.js` maps the
  pointer back to the chart's pixels and draws the canvas with `devicePixelRatio × zoom`, and the tap script of Now
  divides `getBoundingClientRect()`. Checked in Chromium. Not checked: Firefox and Safari, a two-finger
  zoom of a chart under the page zoom.
- **Units:** °C, mm, pressure in mm Hg (the data stays in hPa), wind in m/s. The wind arrow shows where the wind
  goes; the text says where it comes from.
- **Fonts:** text in the phone's system font; numbers in Space Grotesk, Now's big temperature in Inter Tight (only
  weight 200 and the signs of a temperature, 2 KB: fontTools `instancer` at wght 200, then `subset`). Both are
  served from the site (`styles/app.css`).

### Colours

- **The palette and every contrast value:** `src/mriaka/styles/design.css`. The page and the cards are graphite with
  no hue (user, 2026-12-15), so blue keeps its meaning: cold, rain and snow, the sky.
- **How a colour block works:** a `.surface-*` class sets the colour variables (`--color-text`, `--color-sec`,
  `--color-cold`, ...) again for everything inside the block, so the same Tailwind classes, the weather icons and the
  temperature colours become the block's own colours with no change in the templates. **A popover must not sit
  inside a block**: it would take the block's colours on the dark card.
- **Colour blocks on every page** (user, 2026-12-05): the first block of a page is the main one. **Charts stay on the
  dark cards**: their colours are made for a dark background.
- **Contrast:** `tests/test_design.py` checks every text colour against every background it is used on (WCAG AA
  4.5:1, 3:1 for a shape; a gradient on both ends), and that every variant sets all text colours again. Where no blue
  or orange passes (the gold-to-coral block), the temperatures are ink and the number carries the meaning.
  **Colour is never the only signal:** the number is always next to it.
- **One pair of temperature colours per block** (user, 2026-12-18): every temperature graphic (the bars of Now's
  days and Months, History's record scale, a Tomorrow badge) takes the block's `--color-temp-cold` /
  `--color-temp-warm`, bright like the lines of the charts; the numbers keep `--color-cold` / `--color-warm`
  (4.5:1). Not the text colours for a bar: on lavender they are a dark brown and indigo, and a +7° day looked
  dark. A graphic has no 3:1 floor (the bars' orange is 2.0:1 on lavender): its number always stands next to it.
  Near 0 °C a bar fades towards transparent (`.temp-bar`, sheet DM2), so 1° and 7° look different on any block;
  the stops in °C are `export.column_stops` (Now's days: full at the week's lowest and highest, a step at 0 °C) and `BAR_STOPS_C` (Months).
- **One night on Now: the sun under the horizon** (user, 2026-12-18), from `sun.py` for every block: the weather
  block's sky and icon, the sun and the moon of the next hours and the sun card all turn at the sunset and the sunrise, and `static/now.js`
  turns the weather block and the card at the same minute while the page is open. Not the source's `is_day` (a
  15-minute step, so the weather block went dark up to 15 min after the sunset), and not a later switch in the
  twilight (the card stayed pink until 16:54 under a dark weather block on a cloudy 17 Dec). The twilight is a
  colour, not a moment: the ends of the card's night strip (`sun.sky_marks`). The card ignores the clouds; the
  weather block shows them.

### Design system

- **The whole look in one file** (2026-12-05): `design.css`, in three levels, like constants, classes and modifiers:
  tokens (`@theme`; Tailwind makes `bg-card`, `text-muted`, `mx-gutter` from them, and `charts.py` reads the colours
  from the same block), components (`class="card"`), and variants named by role, not by colour (`surface-main`). The
  file's header lists them. The shapes that need markup are macros in `_macros.html.j2`.
- **To restyle the site,** edit only `design.css` and run the tests. Three parts of the look live elsewhere, on
  purpose: the icon sizes (`ICON_SIZE` in `templates/_icons.html.j2`: a template needs numbers), the chart font
  sizes (12 and 14 px in `charts.py`) and the 8 colours of the warming stripes (`STRIPE_COLOURS` in `export_cgo.py`:
  a data palette that stays the same on any theme).
- **One rule per kind of block, kept in its macro:** the section title (`section_head`: inside the first block of its
  section; a group of small cards is one card), the chart card (`chart`: title, chart, then what explains it, 16 px
  free on every side), the table (`table_head`), the ⓘ card (`chart_info`). A page that needs another shape changes
  the macro, not one page.
- **A card that opens** always shows the same sign at its right end: an arrow in a soft round button
  (`disclosure_arrow` in a `<summary class="disclosure">`, sheet OP1, 2027-01-01). Not a bare grey arrow: a new visitor
  did not see that the card opens. The circle takes its tint from the card's text colour, so it fits every block by
  day and at night.
- **A day's range** has two forms: a row of a list with a bar (`temperature_range`: Months) and a line of
  text, "−4° · 0°" (`temperature_pair`: Now's today line and Tomorrow), each number in its temperature colour
  (sheet DD1, 2026-12-16). Not "…": under a big number the dots sit on the baseline and read as a gap. Not a dash:
  on a frosty day it stands next to a minus, "−8° – −2°", and reads as a subtraction (sheet DC). Not a colour per
  role (low blue, high warm): on the rest of the site a colour means the temperature, so "−2°" would look warm.
- **One line for every card** (user, 2026-12-05): the content of every card starts 16 px inside it, so the texts of
  cards one under another line up. A chart card gets there with 8 px of its own padding plus the chart's
  (`charts.GRID_LEFT`), and `static/charts.js` (`fitSides`) moves the plot after the layout, because ECharts'
  `containLabel` keeps room for hidden labels. A block marked `data-centred` is off the line on purpose.

#### Scales

The templates use only the scales of `design.css` `@theme` (user, 2026-12-05): spacing steps of 2, 4, 8, 12, 16 and
24 px plus the named roles (`gutter`, `title`, `stack`, `section`), the corners, six text sizes and two weights.
`tests/test_design.py` refuses any other value in the templates and in `build.py`, with a short list of measured
exceptions; without the test the scales drifted twice. Positions and sizes (`top-*`, `h-*`, a border width) have no
scale.

- A page has one small gap (8 px, `stack`) and one big one (16 px, `section`). **Not 12 px between blocks:** it made
  Now 16 px taller than the Pixel 7a screen.
- **The font and the weight come from the role of the text, not from the place** (a title, a label, a value made of
  digits, the main number of a card): the roles are in the `@theme` comment of `design.css`.

## Charts

- **Contract:** `src/mriaka/charts.py` builds ECharts options as Python dicts (`base_option`, `write_chart`), and the
  page embeds them as JSON. The JSON has no JavaScript functions, and the x axis uses categories with labels made in
  Python (Kyiv clock times), so the browser never computes time zones. Not an ECharts time axis: it shows the
  browser's clock. `static/charts.js` changes an option only for the real minus sign and the equal sides.
- **Custom ECharts 6.1.0 build** (`scripts/build_echarts.sh` + `scripts/echarts_entry.js`, no npm): only Line, Bar,
  Grid, Tooltip, DataZoomInside, MarkLine, MarkArea, Legend and the Canvas renderer (198 KB gzip against 240 KB for
  `echarts.common.min.js`). **It has no `title`, no `visualMap` and no scatter series**: a gradient stands in for
  `visualMap` (`export.degree_colours`), and dots are a line series with an invisible line. A new chart type = a new
  part in `echarts_entry.js` and a rebuild. The file is committed with its LICENSE and NOTICE.
- **The heat map of the air is HTML, not ECharts** (`.air-map` in `design.css`): the custom build has no heat map, and
  288 cells in the page add 1.1 KB gzip.
- **Chart info (ⓘ)** (2026-12-07): every chart and the Months tables have a small ⓘ after
  the section title; a tap opens a card
  over the page (HTML `popover`, no JavaScript) with what the block shows, how it is made and its sources. It has no close
  button: a tap outside the card closes it and does nothing else (how: `popover_card` in `_macros.html.j2`). A test
  checks that every `popovertarget` names a popover on the same page (a wrong id fails silently). The text of every
  ⓘ card follows one rule (user, 2026-12-07 and 2026-12-14):
  1. **No key of marks:** the legend under the chart has them; a colour that needs words gets them in a sentence.
  2. **At most two short sentences**, only for what the block does not say itself: how it is made, a limit ("the
     last days have fewer"). Numbers come from the data, never typed.
  3. Last: **"Data: …"** with the provider links.

  No sentence repeats the title or the sentence on the page; no link to How it works (the footer has it).
- **The cards of Now's details are not ⓘ cards** (user, 2026-12-28): they explain the number itself to a reader who
  does not know it, so they are longer and have no "Data: …": the row's number, a line about now
  (`build.detail_lines`), then two to four sentences in everyday words.

## PWA

The site can be installed on a phone and works offline. Checked on Android with Firefox: it opens as a separate app,
offline pages work, and the "Offline" line shows. The details of each rule are in `templates/sw.js.j2`.

- **The data is inside the HTML**, so pages are network first (fresh when online, the cache after 4 s or offline),
  and `static/` is cache first.
- **The cache name is a hash of the code** (`build.code_version`), not the build time: a data run does not make the
  phone download ECharts again. The precache holds every page and `PRECACHE_STATIC`, so the whole site opens offline
  after one visit.
- **Fast start from the home screen:** a saved page is still current until the next pipeline run after its
  `Last-Modified`, so it shows at once and refreshes in the background (FCP of Now from the icon at RTT 600 ms:
  744 → 140 ms, Chromium, CPU ×4). `RUN_MINUTE_UTC` and `RUN_EVERY_MINUTES` in `build.py` must match the Worker's
  cron (a test). A code deploy shows at once: the new worker precaches the new pages, and `pwa.js` reloads the page
  once on `controllerchange`.
- **Project page** `…github.io/mriaka/`: every path is relative; `sw.js` is at the site root (a worker controls only
  its folder); the manifest is in `static/` (`id` / `scope` = `../`).
- **A new icon design needs new file names and a new `start_url`** (`../index.html?icon=<design>`): a phone keeps an
  icon by its URL, and Firefox Android keeps a home-screen shortcut (and its icon) by its `start_url`. A test keeps
  the `start_url` equal to the icon file names; `scripts/render_icons.sh` renders the PNGs (committed, not rendered in
  CI). An old shortcut keeps its old icon: remove it, then add the app again. Firefox makes a shortcut only for an
  icon of 192 px or more.

## Build

- **Export → JSON → pages:** `export.py` (Now and its days), `export_months.py`, `export_history.py` (with `export_cgo.py`
  for the official ЦГО series) and `export_common.py` (what they share) read the marts read-only into Polars with an
  explicit schema and write `site/data/*.json`; no row for today is an error. `build.py` renders every page with
  Jinja2 and `StrictUndefined`, so a missing field fails the build instead of showing an empty cell.
- **Tailwind v4 standalone CLI** (`scripts/tailwind.sh`, a pinned binary checked by SHA-256; no npm, no daisyUI). The
  CSS is built on every run, not committed, so it never drifts from the templates. **A class that only Python returns
  must be in a file that `app.css` names with `@source`** (`build.py`, `export_common.py`, `static/charts.js`), or Tailwind drops it.

## Quality checks

- **Phone sizes:** `uv run scripts/screens.py [page ...]` opens every built page on 11 phones and the owner's laptop
  and reports, per page and phone, whether it fits, overflows, cuts text, leaves a card off the 16 px line or logs an
  error (its docstring has the list of phones and checks). It needs phone emulation: a plain
  `chromium --headless --window-size=360,...` lays the page out 500 px wide and only crops the picture.
- **The iPhone 16 app row** is a 393×793 web view with a 34 px home bar: the row sets `--safe-bottom`, because
  Chromium's `env()` is 0 ([WebKit bug 301994](https://bugs.webkit.org/show_bug.cgi?id=301994); not measured on a
  device).
- **CI runs it** on the sample's pages, on the main phone, by day and at night (`--clock`, because `now.js` moves Now
  to the time it is opened): a red CI blocks `main` ([architecture.md](architecture.md#ci)). **The pre-commit hook
  runs the same check** with the same sample and clocks when a commit changes an input of the site. Not on local
  data: a commit too high on the sample passed there, and CI went red later (2026-12-14). The sample is one data
  state: live data can still add a line (a warning, a longer rain text).
- **No test for a design choice** (a colour, a gap, the order of blocks): the phone check shows it, and such a test
  only breaks on the next design change. The tests check numbers the eye cannot: contrast and the scales.
- **Lighthouse** (mobile, local): 99–100 in Performance, Accessibility and Best practices on every page
  ([below](#lighthouse-with-snap-chromium)).
- **Phone screenshots in the README** come from a local build on fresh data: snap Chromium at 390×844, scale 2, only
  the first screen, WebP quality 82.

### Lighthouse with snap Chromium

`chrome-launcher` cannot start the snap Chromium by itself ("waiting for dynamic debugging port"). What works: start
Chromium with `--remote-debugging-port=9333` and a `--user-data-dir` in a folder the snap Chromium may write to, then
run `npx lighthouse@12 <url> --port=9333`.

To measure on a slow network: the Chromium network emulation does not slow down requests from the service worker,
and on `127.0.0.1` it does not slow down anything. Serve the site on the machine's network address with gzip, or add
the delay in the local server.
