# Front end

A static, mobile-first, multi-page site in English. All logic and data stay in Python: the browser only draws.
The pipeline that produces the data is in [architecture.md](architecture.md).

- [Pages](#pages): what each page shows, and the rules of each page.
- [Design](#design): layout, colours and the design system (`design.css`).
- [Charts](#charts): ECharts options from Python, the custom ECharts build.
- [PWA](#pwa): offline use, the service worker, the app icon.
- [Build](#build): export, Jinja, Tailwind.
- [Quality checks](#quality-checks): Lighthouse, the phone check.

## Pages

| Page | Content | Data |
|---|---|---|
| **Now** (`index.html`) | The weather now on its sky, today's min … max and the next rain; the next 6 hours; the sun and the moon; Tomorrow (a tap opens its hours); details in 2 columns. See [Now](#now) | `mart_now`, `mart_hourly`, `mart_daily` |
| **7 days** | One phone screen: one line per day (icon with the chance of rain or snow, min, a temperature bar on the week's scale, max, rain over wind, a chevron); a tap opens the day: its 3-hour blocks and a temperature curve, as on Now's Tomorrow card; under the list an hourly chart of the week (the temperature coloured by degrees with the models' range, the nights, the rain or snow of each hour; since 2026-12-07) | `mart_daily`, `mart_hourly` |
| **Months** | The 45-day outlook (EC46 + GEFS + GEM) with a strip that fades as the runs disagree; two small tables: weeks as a forecast bar over the normal, the next 6 months against SEAS5's own usual weather | `mart_extended*`, `mart_seasonal` |
| **History** | "On this day" (the station's records since 1881 as a scale, with the normal and today's forecast on it, and today among all the years as a dot plot), the trend of the 15 days around the date since 1881, the observatory's last 12 months against the official normal (moved from Months on 2026-12-04: it is the past), and warming stripes since 1881 | `mart_on_this_day`, `mart_station_daily`, `mart_this_day_by_year`, `mart_daily`, `mart_cgo_monthly`, `mart_cgo_yearly` |
| **Sources** (`sources.html`), **How it works** (`how-it-works.html`) | Full credits and licences on one phone screen (one card, a row per provider); the pipeline in 5 steps, the enabled sources and their schedule (from `config.toml`), the rules of the mean | config |

Sources and How it works are linked from the footer, not from the bottom menu. The bottom menu has the four main
pages. More History charts are planned (records, past years, wind rose, calendar heatmap, comparison of sources),
and a Map page.

### Now

- **One screen** (user, 2026-12-05): Now fits one Pixel 7a screen (412×839 in Chrome, 412×915 as an app) and the
  iPhone 16 app, by day and at night; `scripts/screens.py` checks it ([Quality checks](#quality-checks)). On a
  taller screen the weather block (`flex-1`, at most 26rem) takes the free height of the
  [page frame](#design-system). The blocks are 8 px apart (`page-block`, [Scales](#scales)).
- **Header:** Kyiv, the date, and "updated HH:MM" on the right of the date's line (2026-12-06).
- **Next hours** (2026-12-15): the next 6 hours as tiles straight on the page, with no card around them: the hour in
  full ("17:00", user 2026-12-10), the icon, the temperature, and no wind (2026-12-06). A day cell has the card
  colour (`bg-card`), a night cell is darker (`--color-night`, after sunset). The chance of rain or snow from 15 %
  is a badge on the icon (7 days «Chance of rain or snow»). The title "Next hours" is only for a screen reader
  (2026-12-14): the hour in each cell says what the row is. The hours, the sun card and the Tomorrow card are
  88 : 66 : 44 px high (4 : 3 : 2).
- **Details** in 2 columns: wind with a direction arrow, humidity, pressure in mm Hg with a trend arrow, clouds,
  rain, and the UV index with its level ("1 · Low", next to the gold sun icon; it replaced the dew point on
  2026-12-06).
- **The weather in words** under the big temperature only when the word says more than the icon (user, 2026-12-06):
  the 28 codes share 9 icons, so "Light snow" stays, "Cloudy" goes (`ICON_SAYS_ALL` in `weather_codes.py`). Small
  letters, "freezing rain · feels like −9°" (user, 2026-12-07): a note, not a sentence.
- **The rain line** ("❄ from 18:00", "❄ now"): the kind is an icon (user, 2026-12-07: read faster than a word), the
  same as the Tomorrow badge (`precipitation_icon()`), in the text colour of the sky (no blue passes 4.5:1 there).
  When no hour of the rest of today reaches `wet_hour_mm` but together they do, it says "❄ on and off" (5 Dec:
  0.86 mm in 24 hours, the wettest hour 0.093 mm). Dry says nothing (user, 2026-12-06). A phrase that only repeats
  the weather now is left out (user, 2026-12-05).
- **A wet hour** is ≥ `wet_hour_mm` (0.1 mm) in the model mean, the same rule as in dbt
  ([data-model.md](data-model.md#the-rules-of-the-mean)), so "0.1 mm" (a rounded 0.05) never contradicts "dry".
- **Pressure trend** over 3 hours: a change below 1 hPa is "steady" (our rule, `PRESSURE_STEADY_HPA` in `build.py`).
- **Stale data** (user, 2026-12-05): only Now shows it, as a warning icon in the top right corner of the weather
  block; a tap opens the list of stale sources over the page (the HTML `popover`), so no page gets taller. The list
  sits after the weather block, not inside it ("How a colour block works" in [Colours](#colours)).
- **Sunrise and sunset** are computed with `astral` (NOAA equations), not downloaded; they match Open-Meteo to the
  minute (a test). `static/now.js` recomputes the sun's position and "Sunset in …" on open and every minute: the
  page changes only when a run brings new data. Without JavaScript the build values show.
- **The moon at night** (user, 2026-12-05): `astral` gives the moonrises, the moonsets and the moon's age; the arc
  runs from the moon's own rise to its set. A moon below the horizon is not drawn (waiting at the end of the arc it
  looked stuck). The phase is drawn (waxing = lit on the right); the picture before the night's length is the same
  moon in today's phase (`moon_phase_path`, user 2026-12-14). `now.json` carries the events of 4 UTC dates, so
  `now.js` moves the moon in a page opened hours later. Checked against the US Naval Observatory on 4 dates of Dec
  2026: rise and set to the minute, the lit share within 1–2 % (a test). `astral.moon.phase()` counts a 28-unit
  cycle (0 new, 14 full).
- **How the sun and the moon look** (user, 2026-12-05): a realistic sun with 8 short rays that turn once in 24 s;
  the sky it has passed is filled with warm light. Its colours follow the hour: `sun_state` gives `noon` (0 at
  sunrise and sunset, 1 at midday) as `--noon`, and `.sky-arc` mixes a "low" and a "noon" colour with
  `color-mix()`. "Reduce motion" gets still rays. The moon is cream, its dark side faint, with a glow of opacity
  0.15 + 0.6 × lit share. The arc is decoration (`aria-hidden`); a screen reader hears its times from a hidden line
  (`#arc-said`), so its light colours need no contrast rule.
  **The arc sits in the middle of the card** (user, 2026-12-08): 14 px above the arc and 14 px under the times
  (`viewBox 0 -1 96 57`). The card keeps its size, so the arc is 30 units high (`ARC_RY`) to leave room for the
  rays of the midday sun.
- **Stars at night** (user, 2026-12-05): 12 dots and 3 sparkles on the sun card from sunset to sunrise; two sparkles
  twinkle. The moon's dark side is opaque, so no star shows through it. **No star behind a text** (user,
  2026-12-06). Not places as shares of the card (%): a share of the width lands on the text on some phone. Each
  star belongs to the part it keeps clear of (`build.NIGHT_STARS`): the arc's stars in the arc's units, the text's
  stars from the text's edges, and the stars on the right in a layer that takes only the width the text leaves.
  `tests/test_build.py` checks the places; checked with Playwright on the phones of `scripts/screens.py`
  (2026-12-06) with the widest texts of a year.
- **The big line of the sun card is the state of the sky** (user, 2026-12-06; `build.sky_lines`, the same rule in
  `now.js`), not a fixed "07:43 – 15:54", which at 16:11 was a day that had ended.

  | Moment | Big line | Under the arc |
  |---|---|---|
  | Day | "Sunset in 3 h 54 min" | sunrise and sunset, "07:43 … 15:54" |
  | Night, the moon's pass begins ≥ 1 h before the sunrise | the event that comes first: "Moonrise at 03:40", "Moonset in 2 h 10 min", or "Sunrise in 2 h 10 min" when the moon sets after the sunrise | the moon's rise and set, "03:40 … 13:10" |
  | Night, otherwise | "Sunrise in 9 h 20 min" | the coming day's sunrise and sunset |

  **The moon counts only from an hour before the sunrise** (2026-12-08, `MOON_LEAD_MIN`): on 8 Dec the moon rose at
  07:37 and the sun at 07:46, and the card said "Moonrise at 07:37" over an empty arc all night. The moon's event is
  the big line only when it comes before the sunrise; then a small muted line under it says "Sunrise in 4 h 44 min",
  drawn 1.5 px up (`-translate-y-[1.5px]`), so the gaps between the three lines are equal (user, 2026-12-14). Not
  `relative -top-*`: it moves text only in whole steps of about 1.1 px.

  Under the big line: the day's and the night's length, "☀ 8 h 11 min ☾ 15 h 50 min" (user, 2026-12-06); at night
  the day is the coming one. A night's length comes from astral, sunset to the next sunrise, not 24 h minus a day.
  The sun's events are always a countdown; the moon's are a countdown up to 3 hours, then the clock time
  (`MOON_COUNTDOWN_MAX_MIN`): "Moonrise in 14 h 17 min" was hard to read.
- **Tomorrow is one line** (user, 2026-12-07): the 28 px icon, "Tomorrow" (14 px, not bold), the range and two
  badges; on a 360 px phone the badges wrap under the range. No wind (user, 2026-12-06). The comparison with today
  uses the highest temperatures as the page shows them (whole degrees). An 18 px chevron on the right (2026-12-14);
  its box overlaps the gap before it (`-ml-2`), so the badges still fit one line at 390 px.
- **Tomorrow's badges** (user, 2026-12-07): a round badge with a red arrow up or a blue arrow down and the degrees
  against today, or a grey "±0°" (not "= today": too wide at 412 px); then a light-blue badge with a snowflake or a
  drop, the amount and the chance ("0.8 mm · 94%", from 15 %), or a grey "dry"; no amount but a chance from 15 %
  shows the drop and the chance alone. A screen reader hears the kind and "warmer / colder than today". `.pill`: a
  14–16 % tint of the scale colour behind the block's dark warm or cold text; the arrow has its own shade
  (`--color-mark-warm`, `--color-mark-cold`): the scale's red is only 2.8:1 on its own tint, and a shape needs 3:1.
- **Tomorrow's hours** (a tap on the card, macro `day_curve`): a faint panel (2 % ink), a column per 3 hours with
  the time, the icon (icons without rain or snow are lifted 3.6 units, `CLOUD_UP_ICONS`, so the clouds are on one
  line) and the chance from 15 % as blue digits (`--color-chance`). The night is 2 % more (more put the muted times
  under 4.5:1), from the real sunset to the sunrise (`build.night_bands`; not a block's `is_day`: it shaded the
  whole 15:00 column though the sun sets at 15:53 in December). A temperature curve, 52 px high, with an area that
  fades downwards: the block's mean with a dot and its value in the middle of each column, the line on to both edges
  through 00:00 (`build.temperature_curve`: at least 6° high, so a flat day looks flat).

### 7 days

- **One screen** (user, 2026-12-04): a day is one line (min 44 px), no footnote. An opened day shows its hours as on
  Now's Tomorrow card (macro `day_curve`, user 2026-12-14), on the list's own lavender, with the darker blues of that
  block; no number of models. A block's chance is the max of its hours. A day line keeps its place when a day opens
  (user, 2026-12-14): a small script in `7-days.html.j2` fixes every line at its height at the first tap (in CSS px:
  divided by the zoom), else the tapped line jumped 11 px up. The list and the chart card share the free height of
  the [page frame](#design-system) about 65 / 35 (user, 2026-12-07): the chart at least 10rem (8rem on a short
  screen, `short:`, for the iPhone 16 app), the card at most 24rem.
- **Hourly chart under the list** (user, 2026-12-07): every hour from now to the end of the last day
  (`hourly_chart`). The line is coloured by degrees as the day's bar: a vertical gradient over the line's range
  (`degree_colours`; the ECharts build has no visualMap). The models' range is a band (`line_2` at 45 %), the
  nights darker areas, the rain or snow aqua bars on a second y axis of at least 2 mm. Legend: "°C", "precip. mm",
  "forecast spread". The x axis has the day's number in the middle of its hours ("Mon 7" collided at 412 px). The
  hours are Kyiv clock categories, not an ECharts time axis (it uses the browser's clock); the night areas use hour
  indexes, as 03:00 is twice in the last night of October. Not without the band: the y axis then narrows to the
  line, so a 2° swing looks big.
- **Columns of a day line** (user, 2026-12-05): min, a temperature bar, max. min and max are fixed columns (28 px, or
  36 px when a value of the week has two digits); a highest value ≥ 0 keeps an invisible minus in front, so the
  digits line up. The day label is 14 px and 400 (user, 2026-12-14: the temperatures lead). Rain or snow over the
  wind in one 52 px column (user, 2026-12-14), which leaves room for an 18 px chevron (a tap on a day was not seen);
  a day without hours keeps an invisible chevron, so its columns stay in line.
- **Temperature bar** (user, 2026-12-05): the grey track is the week, from its lowest min to its highest max; the
  coloured part is the day's min … max (`temperature_bar`, in %). The colour says the degrees: frost blue below
  0 °C, warm brown above, mixed between ±0.75 °C (`BAR_STOPS_C`; `--color-bar-*`, each ≥ 3:1, a test); the stops
  are in % of each day's bar, so the same °C has the same colour on every line. The bar is `aria-hidden`.
  Months' "Week by week" has a bar too (the week's mean daily low and high), **drawn over the normal with no grey
  track** (2026-12-07; `temperature_range` with `normal`): a track that ended at the numbers read as the normal. A
  light band (`.normal-band`) is the week's 1991–2020 normal (forecast − the mart's anomaly), on one scale with the
  forecast; no key. "Next 6
  months" keeps "+1.3° warmer": SEAS5 gives only anomalies. The tables say "Precip." ("Precip. (norm)", cells
  "8 mm (11)"), as 7 days and Now (user, 2026-12-05).
- **Rain on a day:** "in N of M models" counts the models with ≥ 1 mm; a dry day says "dry", with the size, weight
  and colour of the amounts (user, 2026-12-05: a quieter "dry" stood out). No models' range with only one source.
- **Chance of rain or snow** (user, 2026-12-05): only from 15 % on (`PROBABILITY_MIN_PCT`), as an aqua badge on the
  top right corner of the icon (macro `chance`, `.chance-badge`): navy 10 px digits on `--color-rain`, a 1.5 px
  ring, 2 px below the icon's top (2026-12-08: higher, it covered the hour above); `absolute`, so a line keeps its
  height. On 7 days the icon column is 40 px (in 28 px the badge covered "−10°"); in an opened day it is a line
  under the icon (`.in-flow`). Now's hours show the hour's chance (`mart_hourly.precipitation_probability_pct`).
  Not a line under every hour icon: without rain or snow it was an empty band. 10 px is the only text under the
  type scale's 12 px: a short number. A test checks the badge's contrast and that it is not `--color-cold`.
- **Hour blocks:** 8 blocks of 3 hours (00, 03 … 21 Kyiv) in a `<details>` element, no JavaScript. A block has the
  temperature of its first hour and the mean of its hours (`temperature_mean_c`, for the curve), the rain sum, the
  most severe code, and day or night at its middle; each day has its `sunrise` and `sunset`. Today starts with the
  block that contains "now".

### Months

- One chart (the 45 days) and two tables whose header says the reference, so a cell is only "+1.2°" or "+2 mm"
  (user, 2026-12-04: less text, fewer charts); no SEAS5 bar chart, because it repeated the table.
- "Near normal" = a rounded difference below 0.5° (our rule, `NEAR_NORMAL_C` in `export_common.py`).
- **The 45-day card is the coloured header of its chart** (user, 2026-12-08: the two looked cut apart): one block,
  no gap. The big line and the colour say the 45 days against the normal, in three steps of the Now colours
  (`step-usual`, `step-colder`, `step-warmer`): a mean of 45 days swings far less than one day, so Now's five cuts
  would call it usual nearly always. The small line adds the 45 days against today, in whole degrees (today = the
  first day of the same ensemble). Not against today as the colour: in winter it says "colder" most days, because
  the normal itself falls (by 2.6 °C in the 45 days from 2026-12-08).
- The y axis of the 45-day chart is the shortest of the steps 2, 4, 5 and 10 with at most 6 gaps
  (`temperature_scale`; step 5 alone left half of the plot empty).
- Every week says its number of models ("3 models", small and muted; user, 2026-12-05).
- Only future days, weeks and months. The legend is HTML, visible without JavaScript, inside the chart card.
- **How sure, not how wide** (user, 2026-12-08): no band from the coldest to the warmest run. Over 103 runs such a
  band went from −26.6 to +10.9 °C on 19 Dec: it hid the mean lines and read as "it could be −27". A thin strip
  under the plot (`export_months.outlook_chart`, a second grid on the same days) is full `sec` colour while the
  spread is at most 15 °C and fades to 12 % from 35 °C. The spread is smoothed over 5 days (a raw strip flickered)
  and kept as a running maximum: a forecast does not get surer further ahead. The key: a gradient "sure → unsure".
  The strip grid gets an invisible y label as wide as the plot's widest, so both start at the same x; for that the
  plot's y scale is set in Python.
- The day labels of this chart are "07.12" (user 2026-12-08), not "7 Dec": six weeks of days need short labels.

### History

- **Text** (user, 2026-12-04: nothing folded): no `<details>`; each section header has the range of its data on the
  right (not the stripes: their title says the first year), then one takeaway sentence above the chart (user,
  2026-12-07: the page had about 14 lines of small text; how the numbers are made is in the ⓘ card). No "updated"
  time in the header (the page changes once a day). Why the records come from the station alone:
  [data-model.md](data-model.md).
- **Records block** (user, 2026-12-04): one card with a scale from the record low (0 %) to the record high (100 %), a
  cold → warm gradient; the day's normal min … max is a band on it and today's forecast (`mart_daily`) a frame. The
  export computes the positions in % (`scale_part`, a value beyond a record stays at the end); without a forecast
  for today the frame is left out. The record numbers are `text-lg`. The wettest day is the last line of the card.
- **Today among the years** (user, 2026-12-05): a dot plot of the calendar day's mean temperature
  (`mart_station_daily`) in every past year, in 1 °C columns that start at the day's normal, so a column is all warm
  or all cold; an accent line at today's forecast mean. Not every year's max and min: it hid the story in noise. The
  sentence: "Today is warmer than N % of the years since 1881" (the share of years with a strictly colder mean);
  the key: "colder than normal", "warmer than normal". The dots are a `line` series with a 0-width line: the
  ECharts build has no scatter chart.
- **15 days around this day** (2026-12-05): one sentence, "Warmer by 0.1° every 10 years since 1881", or "…, but the
  years differ so much that this can be chance" when the 95 % range of the trend reaches zero
  ([data-model.md](data-model.md)). One dot per year and a trend line, all years with no zoom; labels at the ends
  and every 40th year, none closer than 15 years to an end (`trend_labels`). The dots need `showAllSymbol: true`:
  on a category axis ECharts hides symbols that would touch. Fewer than 3 years: no section.
- **No block of daily anomalies** (user, 2026-12-14: "not useful"): it told the story of "The last 12 months" with
  more noise, and it ended a few days back (the archives are late).
- **The last 12 months:** each bar carries its number (above a warm bar, below a cold one); no table (user,
  2026-12-04: it repeated the chart). The sentence counts only the warmer months ("8 of 12 months warmer than the
  1991–2020 normal"). The ЦГО terms ask for a link to the source: it is in the chart's ⓘ card and on the Sources page
  ([sources.md](sources.md)), not under the chart.
- **Warming stripes** (Ed Hawkins' design, showyourstripes.info): one stripe per year, 1881 to the last full year;
  the 8 classes of ColorBrewer RdBu on a scale of ±2.6 standard deviations of the yearly anomalies (as
  showyourstripes.info); a year without a value has no stripe. One full-height bar series and an invisible line
  series with the anomaly, for the tooltip "2024: +2.4° from normal". The sentence: "The N warmest years are all
  since Y" (2026-12-07); it does not cut through a tie, so N can be below 10.

### Sources and How it works

- The headers have no date: these pages do not change with the data (user, 2026-12-05).
- The link to the code is only on How it works, not in the footer and not on Sources (user, 2026-12-05).
- Sources is one card that takes the free height of the screen (each row an equal share, its text in the middle; at
  most 50rem). The note "The site averages these sources and changes nothing else." is under the card (user,
  2026-12-08: it is about all the sources). CGO has no standard licence: its label is "Terms of use", a link to its
  site (user, 2026-12-08).
- How it works, "The rules of the mean" (user, 2026-12-08: five long sentences were a wall of text): rows of one
  card, each with a gold line icon, a title and one short line; History is the last row, with a timeline of when
  each source starts (1881 Kyiv weather station; 1940 ERA5; 1981 NASA POWER). The reasons are in
  [data-model.md](data-model.md).
- How it works, the top (user, 2026-12-08): a gold card with four numbers (sources, minutes between runs, minutes
  per run, servers; centred, `data-centred`) and the five pipeline steps, each with a gold line icon, a short title,
  one sentence and one fact. **No number on the page is typed in** (user, 2026-12-08): the counts come from
  `site_context` (config, the oldest `start_date`, the folders of `dbt/models`); the rest is measured by the run
  (`build.py` `MEASURED`: the time to make the pages, and after `python -m mriaka.build --measure`, the last
  pipeline step, the gzipped CSS, the site size and the run time; "…" in a local build and in CI).
- Attribution is data, not template text: each `[providers.*]` in `config.toml` has `name`, `home`, `licence`,
  `licence_url`, `credit` and `short`.

## Design

### Layout and text

- **Layout:** one column, a bottom navigation bar, touch targets of at least 44 px, chart tooltips on tap, chart zoom
  with two fingers (`dataZoom` inside, no slider), except the History charts that show all their data at once.
- **A bigger screen shows the phone, bigger** (2026-12-05): the page is laid out at most as big as the Pixel 7a
  screen (412×839) and drawn bigger with CSS `zoom` = min(height / 839, width / 412), never below 1 (a 1920×1080
  laptop window 1.29), so a tall screen gets no empty band above the footer. An inline script in `<head>`
  (`base.html.j2`) sets `--zoom` before the first paint; `design.css` sets `html { zoom }` and divides the frame's
  `100svh` by the zoom (Chromium zooms `svh` too). Under the zoom Chromium gives `offsetX` in screen pixels, so the
  tooltip named the next day: `static/charts.js` sets the pointer position again in the chart's pixels and draws
  the canvas with `devicePixelRatio × zoom`. Checked in Chromium. Not checked: Firefox and Safari, a two-finger zoom
  of a chart under the page zoom.
- **Links are underlined** (WCAG 1.4.1), the footer's too (user, 2026-12-08); only the menu, with its icons, is not.
  The footer does not link the open page: Sources and How it works show their own name as plain text
  (`aria-current="page"`), as the menu marks its open tab (`page_file`, `build.render`).
- **Number font:** Space Grotesk (OFL), served from the site (Latin subset, 22 KB, `font-display: swap`, preload), not
  from Google Fonts: nothing sent to a third party. The big temperature of Now: Inter Tight (OFL), only weight 200
  and only the signs of a temperature (2 KB; fontTools `instancer` at wght 200, then `subset`). Text uses the
  phone's system font.
- **Units:** °C, mm, pressure in mm Hg (user, 2026-12-06; the data stays in hPa, `build.pressure_text`), wind in
  m/s. The wind arrow shows where the wind goes ("from" + 180°); the text says where it comes from (NW, 8 points).
- **Footer:** one line, the links to Sources and How it works (user, 2026-12-06). The same gap above and below
  (user, 2026-12-07): `mt-2` and `mb-2 pb-0.5`; the eye counts a link's underline as the footer's bottom, so the gap
  below is counted from the underline (2026-12-08).
- **Page header:** 8 px above the title (`pt-2`; user, 2026-12-06: too much free space at the top).

### Colours

- **Palette** (user, 2026-12-15): a graphite page `#101113` with graphite cards `#2B2E34` (round CM3: the first pair,
  `#17191D` and `#25282E`, was too close to see the cards), no hue, so blue is left for what it means (cold, rain and
  snow, the sky). A gold accent `#F2B632`; the colour blocks: the sun on a lavender card (`#CBC8FD`), Tomorrow on a
  paper card (`#F9F9F7`), the main gold-to-coral block (`#F2B632` → `#FF7A59`) on Months and How it works; the text on
  them is a dark plum ink `#2A0A1E`.
- **The weather block of Now is the sky of the weather now** over a drawing of Kyiv with the Lavra bell tower (user,
  2026-12-14). `build.weather_sky` maps the weather icon and the hour to one of 11 skies (`.sky-w-*`, two colours
  each): by day clear blue, cloudy pearl grey, rain a darker grey, fog milky, a thunderstorm dark; at night a dark
  blue or a grey sky. A light sky has ink text (`surface-sky`), a dark one white text (`surface-sky-dark`); the
  city takes three colours from the sky, its windows lit only on a dark sky. The temperature is centred, Inter
  Tight 200 at 128 px (`.hero-temp`); the weather icon is 22 px, in the line under it (2026-12-15; not over the
  number: it made the page taller than the Pixel 7a). A test checks every text colour on both colours of every sky.
- **The pill "3° colder than usual" keeps the colour of today against the normal** (user, 2026-12-05): today's mean
  ((min + max) / 2) minus the 1991–2020 normal mean of the date, cut into 5 steps at the 10/30/70/90 % points of that
  difference on the same dates (±7 days) of 30 years (`mart_normals`, [data-model.md](data-model.md)). Much colder
  `#B4CCFF → #7E9CF2`, colder `#DCE8FF → #A8C2F5`, usual sand `#F4ECDD → #E2D2BA`, warmer `#F8D766 → #F2B632`, much
  warmer the gold → coral of `surface-main`. A baseline of the date, not of the season: a whole winter of blue would
  say nothing. The step colours a dot in the pill (2026-12-15) and a week of Months (`.step-*`,
  `build.anomaly_step`). The words: "3° colder than usual", "As usual" when the rounded difference is 0 (user,
  2026-12-06). The two cold steps take a slate blue muted text (`#34436B`, `#2C3554`): wine red read red on blue. A
  test checks every text colour of a step on both ends. Without a normal: no pill.
- **The Tomorrow card takes a tint of tomorrow against today** (user, 2026-12-15): warm paper `#FAE3CF` when
  tomorrow's max is 2° or more above today's, cold paper `#DFE8F9` when 2° or more below, plain paper for 0 or 1°
  (`build.tomorrow_tint`; the badge "↑ 1°" already says a small change). The tint replaces the paper colour, so the
  badges and the opened hours stay on it; the muted text and the chance digits are darker there (`#66525D`,
  `#2B47B8`), because the paper's ones are only 4.5:1 on plain paper. A test checks them on both tints.
- **The sun card's background follows the hour** (user, 2026-12-05). Two gradient strips, each 4 times as wide as
  the card; the card shows the quarter around "now" (`background-size: 400%`, `--day-pos` / `--night-pos`). The day
  strip runs dawn (rose `#E7B9D9`) → sunrise (peach) → midday (lavender `#CBC8FD`) → sunset (peach) → dusk (rose);
  the night strip dusk (indigo `#4E4AA0`) → midnight (`#1E2556`) → dawn (violet `#5A4592`), with a rose glow at the
  bottom at dusk and dawn. `sun.sky_marks` computes the points (astral: −6°, −12°, the golden hour at +6°);
  `build.sky_state` and `now.js` interpolate between them every minute. **The switch is one moment** in the middle
  of the blue hour: the text is ink by day and white at night, no colour lets both reach 4.5:1, and a slow
  crossfade left the text below 4.5:1 for about 13 minutes a day. The night is a layer over the day (`::before`)
  that fades in 2 s; "reduce motion" switches at once. A test checks the text on every colour of both strips.
- **The card opens in the state of the moment** (user, 2026-12-05: a page opened after sunset faded from day to
  night on every open, with dark text on the night sky). The card starts with `sky-instant` (no transitions);
  `now.js` is loaded right after the card without `defer`, sets the state and removes the class two frames later.
- **Colour blocks on every page** (user, 2026-12-05). The first block of a page is the main one; charts stay on the
  dark cards, because their colours are made for a dark background. 7 days: the day list `surface-second`, today
  marked only by its label "Today" (no bold, user 2026-12-14). Months: the 45-day summary `surface-main`, Week by
  week `surface-third`, Next 6 months `surface-second`. History: On this day `surface-second`, not the gradient:
  on gold and coral the cold and warm colours become ink, and the record scale needs them; on lavender the scale is
  a vivid blue → orange, the normal a white band and today an indigo frame (`#2e2696`; navy looked black; a test
  keeps the two marks at least 1.5:1 apart). How it works: the intro `surface-main`. Sources: `surface-third`.
- **How a colour block works:** a `.surface-*` class sets the colour variables (`--color-text`, `--color-sec`,
  `--color-cold`, ...) again for everything inside the block, so the same Tailwind classes, the weather icons and the
  temperature colours become the block's dark colours with no change in the templates. A popover must not sit inside
  a block (it would take the block's colours on the dark card).
- **Contrast:** `tests/test_design.py` checks every text colour against every background it is used on (WCAG AA
  4.5:1; a gradient on both ends), and that every variant sets all text colours again. On the weather card no blue
  or orange passes 4.5:1, so the temperatures there are ink and the number carries the meaning.
- **Temperature colour:** below 0 °C (by the shown, rounded value) cold blue, ≥ 25 °C warm orange, else normal text.
  Colour is never the only signal: the number is next to it.

### Design system

- **The whole look in one file** (2026-12-05): `src/mriaka/styles/design.css`, in three levels, like constants,
  classes and modifiers:
  1. tokens (`@theme`): every colour, the fonts, the spacing roles, the corners and the text sizes
     ([Scales](#scales)); Tailwind makes `bg-card`, `text-muted`, `mx-gutter` from them, and `charts.py` reads the
     colours from the same block (`COLOURS`), so the charts follow a new palette;
  2. components: `page-frame`, `nav-bar`, `page-block`, `section`, `card`, `section-title`, `note`, `chart-caption`,
     `legend`, `normal-band`, `rows`, `data-table`, `hour-cell`, `chance-badge`, `pill` (`pill-warm`, `pill-cold`,
     `pill-plain`), `step-pill`, the hours curve (`curve-panel`, `curve-*`), the drawings of Now (`sky-arc`,
     `sky-card` with `sky-day`, `sky-night`, `sky-instant`), and the utilities `num` and `text-body`; a template
     writes `class="card"`, and Tailwind classes next to it still win (`card py-1`). The shapes that need markup are
     macros in `_macros.html.j2`: `page_header`, `section_head`, `chart`, `legend_key`, `hour_cell`, `day_curve`,
     `chance`, `table_head`, `temperature_range`, `provider_link`, and the popovers `popover_card` (the shell),
     `warnings_button` + `warnings_list`, `info_button` + `chart_info`;
  3. variants, named by role and not by colour: `surface-main` (gold → coral), `surface-second` (lavender),
     `surface-third` (paper); `class="card surface-third"`.

  Graphic tokens (`--color-scale-*` for the History record scale, `--color-chance` and `--color-curve` for the hours
  curve) are set again by each block, so the marks stay bright and apart on any background. To restyle the site,
  edit only `design.css` and run the tests ("Contrast" in [Colours](#colours)). Three parts of the look live
  elsewhere, on purpose: the icon sizes (`ICON_SIZE` in `templates/_icons.html.j2`: a template needs numbers), the
  chart font sizes (12 and 14 px in `charts.py`) and the 8 colours of the warming stripes (`STRIPE_COLOURS` in
  `export_cgo.py`: a data palette that stays the same on any theme).
- **One page frame** (2026-12-05): `.page-frame` (in `base.html.j2`) is at least `100svh` minus the bottom menu
  (`--nav-h`), a flex column whose `main` grows, so the footer is at the bottom of the screen on a short page. A
  page gives the free height to one block with `flex-1` and caps it with `max-h-*` (Now: the weather block, 7 days:
  the chart card, Sources: the card). `svh` is the height with the browser bars shown, so nothing jumps while the
  page scrolls. A chart block has `contain-size`: ECharts draws a canvas of whole pixels, so a
  220.5 px block got a 221 px canvas and pushed the 7-days page 1 px past the screen.
- **One section title** (2026-12-05; inside its block since 2026-12-14, user: "all titles of charts and tables in
  their block, not apart"): every section title comes from the macro `section_head` and is inside the first block of
  its section, 4 px above its first part (a chart card: the `chart` macro's `head`, and a sentence with `lead`). A
  group of small cards is one card with the parts as rows (user, 2026-12-14). The one exception is Now's Next
  hours: tiles on the page, a title only for a screen reader ([Now](#now)).
- **One table rule** (user, 2026-12-08: the 7 days list and the Months tables looked like two sites): every table
  or list of rows has a visible title, 16 px values (`.data-table` and the 7 days rows), rain and snow amounts in
  `text-cold`, and column heads only where a cell cannot say what it is (Months: "(11)" is the normal; not 7 days:
  its cells say "mm" and "m/s"). A table of words (How it works: the sources) keeps 14 px (`data-table text-sm`,
  user 2026-12-08: at 16 px three names broke into two lines).
- **One chart card rule** (user, 2026-12-08): the title of a chart (`section_head`, with its ⓘ) is inside the card
  (user, 2026-12-14); the band of the model spread (7 days; Months has the strip) is `line_2` at 45 % with the key
  "forecast spread". The gold summary card of Months is the page's main block, not a chart title.

#### Scales

The templates use only these values (user, 2026-12-05). `tests/test_design.py` refuses any other spacing step,
text size, weight or corner in the templates and in `build.py`, with a short list of measured exceptions; without
the test the scales drifted twice (back since 2026-12-08). Positions and sizes (`top-*`, `h-*`, a border width) have
no scale.

| Scale | Values | Where |
|---|---|---|
| Spacing steps | 2, 4, 8, 12, 16, 24 px (`0.5`, `1`, `2`, `3`, `4`, `6`) | inside cards and rows |
| `gutter` 16 px | the screen edge to a block | `.page-block`, `.section`, the footer: the only places of the page margin |
| `title` 24 px | the screen edge to a title's text | `page_header`, `section_head` (gutter + 8 px) |
| `stack` 8 px | between the blocks of a page, between the parts of a section, a title to its content | `.page-block`, `.section > * + *`; the hour cells have the same `gap-2` |
| `section` 24 px | between the sections of a long page | `.section` |
| Corners | `card` 16 px, `hero` 28 px, `chip` 6 px, `mark` 3 px, `full` | cards and hour cells; the weather block; tool tags, the today frame; legend keys, the normal band; pills, dots, bars |
| Text sizes | 12 `text-xs`, 14 `text-sm`, 16 `text-base`, 18 `text-lg`, 20 `text-xl`, 96 `text-8xl` px | the charts too: labels 12 px, tooltip 14 px; 18 px only for the History records |

So a page has one small gap (8 px) and one big one (24 px). Not 12 px between blocks: it made Now 16 px taller
than the Pixel 7a screen. A spacing role must not be named after a keyword of a static Tailwind class: Tailwind
makes `inline-<role>` (a width) from every `--spacing-<role>`, so a role named `block` made `inline-block` 8 px
wide.

**The font and the weight come from the role of the text**, not from the place (user, 2026-12-05: one card had two
fonts and three weights with no rule):

| Role | Font | Weight | Example |
|---|---|---|---|
| title | system | 600 | "Next 6 months" |
| label: a row label, a column head, a date, a year, a range of dates | system | 400 | "Dec 2026", "Month", "1881 – 2025" |
| value made of digits: a measure, a time as data | `num` (Space Grotesk) | 500 | "+1.3°", "+2 mm", "07:41" |
| the main number of a card or a cell | `num font-semibold` | 600 | the hour temperatures, the History records |
| the temperature of Now's weather block | `hero-temp` (Inter Tight) | 200, 128 px | "−2°" |
| words in a column of values | system | 400 | "as usual", "dry" |

Space Grotesk is served only in 500 and 600 (`app.css` `@font-face`), so `num` alone is 500 and no template needs
`font-medium`. A cell that holds a number or a word takes its font from `value_font` (`build.py`). Today's label on
7 days is 600, the other days 400.
- **Icon sizes** (user, 2026-12-05): one scale, `ICON_SIZE` in `templates/_icons.html.j2`, for every page: `hero`
  22 px (the icon in the line under the temperature on Now, 2026-12-15), `row` 28 px (Next hours, the Tomorrow
  card, the 7 days rows) and `detail` 20 px (the line icons of the details grid; with their 2 px stroke they look
  about as big as the weather icons). Controls (nav tabs, chevron, alert, close) and the 12 px icons inside the
  Tomorrow badges (`.pill`, sized to its 12 px text) keep their own sizes.
- **"Precip. today" has a rain gauge icon** (user, 2026-12-06): a measuring glass with marks, filled to its level,
  because the row shows an amount in mm (a single drop is Humidity's).
- **One optical height of the weather icons** (user, 2026-12-06): a moon 15.7 units high looked a size bigger than a
  cloud of 11.6. Measured with `getBBox()`, the drawings are: moon 14.1, cloud 13.0 × 19.2 (a wide shape looks
  bigger), fog 10, each centred on y = 12. The cloud with rain, snow or thunder is the same cloud, 3.6 units higher.
  The coordinates were rescaled, not `transform="scale()"`, so the stroke stays 1.5.
- **Weather icons in motion** (user, 2026-12-05): our own line icons with CSS motion (`design.css` «Weather icons in
  motion»). Rain and snow fall in every icon; only the big icon on Now (`weather_icon(..., hero=true)`, `wx-hero`)
  also turns its rays, floats its cloud, rocks its moon, drifts its fog and flashes its lightning, so the rows of
  small icons stay calm. "Reduce motion" stops everything (`!important`: the `.wx-hero …` rules are more specific).
  Not the animated Meteocons icons: their white clouds and pale snow were lost on the light cards, and their SVGs
  repeat the same `id`s. A mask (`weather_icon_defs()`, once per page) cuts the cloud's shape, 1 unit wider, out of
  every shape behind a cloud (2026-12-14: the clouds have no fill, so a sun ray, a moon or a lightning showed
  through). The mask lives in a 0 px `<svg>` (a mask inside `display: none` is not drawn). The hero's moon rocks
  around its lower horn, which stays under the cloud.
- **No page transition** (user, 2026-12-06): a click on a nav tab changes the page at once.
- **One style for every chart card** (user, 2026-12-05): inside the card come the title, the chart, then what
  explains it: the summary, the legend (HTML, `legend_key` + the `legend` class, not ECharts' own; lowercase labels,
  user 2026-12-07) and the source. All of it is centred.
- **One vertical rhythm in every chart card** (user, 2026-12-05): 16 px, the plot, 8 px (`axisLabel.margin`), the
  x-axis labels, 12 px (`.chart-caption`; `grid.bottom` is 0), the text under the chart, 16 px to its baseline; a
  legend right under the chart has no margin, after a summary 8 px. The bottom counts to the baseline, as the top
  counts to the top of the digits: the card has 12 px of padding under text (a 12 px line has ~4 px under its
  baseline) and 13 px under the x-axis labels when there is no text. `scripts/screens.py` checks the 12 px.
- **16 px free on every side of a chart card** (user, 2026-12-05): whatever the chart draws starts and ends 16 px
  inside the card, the top y-axis label is 16 px under the card's top. The card has `px-2 pt-4` (the `chart`
  macro); `grid.top` is 0. Left and right are set after the layout by `static/charts.js` (`fitSides`): ECharts'
  containLabel also keeps room for a hidden x-axis label of the first or last category, so the right gap was
  16–24 px and changed with the data (`alignMaxLabel`, `outerBoundsMode` and `hideOverlap` did not change it).
  `fitSides` measures the drawn edges and moves `grid.left`/`right` by the difference (up to 3 passes; it first
  fixes the automatic label interval, else the passes never settled). It needs a chart without animation
  ([Charts](#charts)). `scripts/screens.py` checks the four gaps of every drawn chart on its 11 phones and the
  laptop.
- **One line for every card** (user, 2026-12-05): the content of every other card starts 16 px inside it (`.card`),
  so text in cards one under another is on one line. A chart card has 8 px (`px-2`, a wider chart); its y-axis
  labels start on the same line: `GRID_LEFT = 5` in `charts.py` (16 − 8 − 3 px: `containLabel` puts the label text
  3 px right of `grid.left` whatever the labels are; the cause is not checked). A block marked `data-centred` is
  off the line on purpose (Now's Next hours, the numbers of How it works).
  `scripts/screens.py` checks the line on every card (the leftmost text, icon, swatch or badge) and on the labels of
  every drawn chart, so the pre-commit hook and CI catch a card off the line.

## Charts

- **Chart info (ⓘ)** (2026-12-07): every chart has a small ⓘ after its section title (the 7 days chart has the title
  "Hour by hour" for it). A tap opens a card over the page (HTML `popover`, no JavaScript) with what the chart
  shows, how it is made, the sources with links and the number of models; no link to How it works (user,
  2026-12-07: the footer has it). So the page keeps one sentence per section. Macros `info_button`, `chart_info` and
  the shared shell `popover_card` (also the stale data list); numbers come from the data (`site.forecast_models`,
  `months.json`), provider links from `config.toml` `[providers]`. The button is a 44 px tap area around an 18 px
  icon. The card sits after a colour block, never in it. It needs `my-auto` to open in the middle of the screen
  (Tailwind's reset sets `margin: 0`). A test: every `popovertarget` names a popover on the same page (a wrong id
  fails silently). The Months tables have an ⓘ too (user, 2026-12-07: the normal band; SEAS5's "usual" is its own
  model climate), and so has 7 days "Day by day" (user, 2026-12-14: the number of models, the wind is the day's
  mean).
- **The text of an ⓘ card, for every card** (user, 2026-12-07: "shorter and clearer"):
  1. **No key of marks** (user, 2026-12-14): the legend under the chart has the marks; a colour that needs words
     gets them in a sentence ("each month against the usual").
  2. **At most two short sentences**, only for what the block does not say itself: how it is made, a limit ("the
     last days have fewer"). Numbers come from the data, never typed.
  3. Last: **"Data: …"** with the provider links.
  No sentence repeats the title or the sentence on the page; plain words.
- **Contract:** `src/mriaka/charts.py` builds ECharts options as Python dicts (`base_option`, `write_chart`). The JSON
  has no JavaScript functions, and the X axis uses categories with labels made in Python, so the browser never
  computes time zones.
- **The options are embedded in the page** as `<script type="application/json" id="chart-<name>">` (Jinja `tojson`).
  Not a separate JSON file: every visit waited for one more network-first round trip (7 days at RTT 600 ms: 1457 →
  866 ms).
- **Custom ECharts 6.1.0 build** (`scripts/build_echarts.sh` + `scripts/echarts_entry.js`): it downloads the npm
  tarballs with `curl`, checks `dist.integrity` (sha512) and bundles with esbuild: no npm. Only Line, Bar, Grid,
  Tooltip, DataZoomInside, MarkLine, MarkArea, Legend and the Canvas renderer; it exports only `init`. 198 KB gzip
  against 240 KB for `echarts.common.min.js`. The file is committed in `static/vendor/` with its LICENSE and NOTICE
  (Apache-2.0 §4; d3 and zrender parts: BSD-3). A new chart type = a new part in `echarts_entry.js` + a rebuild.
  The build has no `title` and no `visualMap`.
- **Loading:** `static/charts.js` loads ECharts once, when the first chart comes within 200 px of the screen. 7 days,
  Months and History preload it (`<link rel=preload>`). The service worker saves it at install (`PRECACHE_STATIC`,
  2026-12-06), so a tap from Now to a chart page takes it from the cache; the cost is ~200 KB for every visitor
  whose browser installs the worker, after the first page has loaded.
- **No start animation** (user, 2026-12-06; `"animation": false` in `base_option`): a chart is complete in its first
  frame and drawn once. Charts that come into view together are drawn one per frame.
- **The 7 days spread band** = two stacked lines with `stackStrategy: "all"` (otherwise the band breaks below 0 °C).
  The rain axis max = 2 × max(2, ceil(largest mm)), so 0.3 mm never looks like a downpour.
- **A real minus sign:** ECharts writes negative numbers with a hyphen, and a string template cannot change that.
  `charts.js` turns every `formatter` string into a function that fills the same placeholders (`{value}`, `{a}`/
  `{b}`/`{c}`) and writes "−"; a tooltip without a template gets a `valueFormatter`. `write_chart` refuses any other
  placeholder.

## PWA

The site can be installed on a phone and works offline. Checked on Android with Firefox: it opens as a separate app
(no address bar), offline pages work, and the "Offline" line shows.

- **The data is inside the HTML**, so **pages and `data/` are network first** (fresh when online, the cache only
  offline), and **`static/` is cache first**. An offline page still says "updated 11:17"; `pwa.js` adds "Offline".
- **Cache version = a hash of the code** (`code_version` in `build.py`), not the build time: a data run does not make
  the phone download ECharts again. Precache: the pages in `PAGES` and the files in `PRECACHE_STATIC`, so the whole
  site opens offline after one visit. The precache asks the network with `cache: "no-cache"`
  (2026-12-15): it revalidates, so an old file from the HTTP cache (`max-age=600`) never enters the new cache, and a
  current one comes back as a 304: a chart page that just loaded ECharts does not download its 200 KB again.
- **Network first waits 4 s**, then shows the cache (slow mobile internet); a late answer still updates the cache.
- **Fast start from the home screen.** A saved page is still current until the first run (:17, :37 or :57 UTC)
  after its `Last-Modified` (the deploy time); then the service worker shows it at once and updates the cache in
  the background, otherwise it is network first. No safety margin is needed: until the deploy ends, the network
  serves the old page with the old `Last-Modified`. A manual data run shows one visit later. A code deploy shows at
  once (2026-12-07): the new worker precaches the new pages, takes over the open page, and `pwa.js` reloads it once
  on `controllerchange`. `RUN_MINUTE_UTC` and `RUN_EVERY_MINUTES` in `build.py` must match the Worker's cron (a
  test). Pages are fetched with `{cache: "no-cache", redirect: "manual"}` (a navigation `Request` cannot be passed
  with options); a navigation preload answer whose `Date` is before the last run is fetched again. FCP of Now from
  the icon at RTT 600 ms: 744 → 140 ms (Chromium, CPU ×4); on Firefox Android it did not feel faster (not checked
  why).
- **`ignoreVary`** in cache lookups: GitHub Pages answers `vary: Accept-Encoding`.
- **The dbt docs (`/docs/`) are not cached:** it is one big page (2.9 MB, 0.63 MB gzip), too much for a phone cache.
- Project page `…github.io/mriaka/`: all paths are relative; `sw.js` is at the site root (scope `/mriaka/`); the
  manifest is in `static/` (`id` / `scope` = `../`).
- **Icons:** the PNG icons are rendered from `icons/icon-lavra.svg` by `scripts/render_icons.sh` (Chromium) and
  committed; CI does not render them. The tab icon is `static/favicon-lavra.svg` (drawn for 16–32 px). **A new
  design gets new file names** (2026-12-05): a phone kept the old icon from the same URLs.
- **`start_url` = `../index.html?icon=lavra`** (2026-12-06): Firefox Android names a home-screen shortcut by its
  `start_url` and keeps the old icon for the same `start_url`, even with new icon files. So the `start_url` names
  the icon design, and a test keeps it equal to the icon file names. `sw.js` saves a page without its query, so it
  works offline. An old shortcut keeps its old icon: remove it, then add the app again. Firefox makes a shortcut
  only for an icon of 192 px or more.
- **The icon design** (user, 2026-12-05): Kyiv in drizzle: a low cloud over the Dnipro and the Great Lavra Bell
  Tower on a light blue sky, which stands out on a dark wallpaper; the favicon is the same scene simplified.
  Everything that matters is inside the maskable circle (radius 205 of 512). The tower's lowest tier goes down
  into the hill, so it never floats over the bank.

## Build

- `build.py`: Jinja2 with `StrictUndefined` (a missing field fails the build instead of an empty cell); it reads every
  `site/data/*.json` and `site/data/charts/*.json` by file name.
- Export: `export.py` (Now, 7 days), `export_months.py`, `export_history.py` (with `export_cgo.py` for the blocks of
  the official ЦГО series), and `export_common.py` for what they share (reading the marts, the dbt vars, the freshness
  warnings, the text rules for degrees and "near normal"); DuckDB read-only → Polars with an explicit schema
  → JSON. The thresholds (`wet_day_mm`, `wet_hour_mm`, the normal period) are read from `dbt_project.yml`, so the
  pages and the SQL use one rule. No row for today = an error.
- **Weather codes:** WMO code 97 ("Heavy thunderstorm") is in `weather_codes.py` although Open-Meteo never gives it:
  the MET Norway mapping uses it. An unknown code never breaks the build: "Unknown weather" + a message on stderr.
- **Tailwind v4 standalone CLI** (no npm, no daisyUI): `scripts/tailwind.sh` downloads the pinned binary into
  `.cache/tools/` and checks its SHA-256 against the release's `sha256sums.txt` (a changed file fails the build).
  The CSS is built in the pipeline on every run, not committed, so it can never drift from the templates. Classes
  from Python filters are found through `@source "../build.py"`.

## Quality checks

- **Lighthouse** (mobile, local): 99–100 in Performance, Accessibility and Best practices on every page. How to run
  it with snap Chromium: [below](#lighthouse-with-snap-chromium).
- Phone checks (Firefox Android): pinch zoom on the 7 days chart, screen rotation, speed on mobile internet: all fine.
- **Phone sizes** (2026-12-05): `uv run scripts/screens.py [page ...]` opens every built page on 11 phones and the
  owner's laptop (a 1920×1080 window, zoomed as above; a main device) and prints one line per page and phone:
  `fits` or how many px the page scrolls, content past the right edge, text cut by `overflow: hidden` or an
  ellipsis, console errors and failed requests (exit code 1 on any of them, or when Now, 7 days or Sources do not
  fit the main phone or leave an empty band above the footer), then saves one screenshot sheet per page; `--url`
  checks the live site.
  - The phones are Playwright device presets, popular models from 2023 on: Pixel 7a (also as an installed app,
    412×915), iPhone 16 as an installed app (below), Galaxy S24, Galaxy A55, Pixel 9 Pro XL, Pixel 10, iPhone 17 Pro
    Max, iPhone 16 Plus, iPhone 17, iPhone 16e (360–480 px wide). On an iPhone a preset's viewport is 651–763 px
    high, because Safari's bars take the rest of the screen. Phone emulation is needed: a plain
    `chromium --headless --window-size=360,...` lays the page out 500 px wide and only crops the picture.
  - **The main phone is the owner's Pixel 7a** (user, 2026-12-05): the design is made for it, so the one-screen
    pages must fit it (412×839 in Chrome and 412×915 as an app); on the other phones they may scroll, but nothing
    may pass the right edge.
  - **Now must also fit an iPhone 16 as an installed app** (user, 2026-12-10: on an iPhone 15/16 app, Now scrolled
    and the footer went under the menu). The `iPhone 16 app` row is checked with the main phone (`MUST_FIT`, also in
    CI and the hook), only for Now: a 393×793 web view ([WebKit bug 301994](https://bugs.webkit.org/show_bug.cgi?id=301994);
    not measured on a device) with a 34 px home bar (the row sets `--safe-bottom`: Chromium's `env()` is 0). On a
    screen lower than 52rem (`short:`) the page header is one line and Now's detail rows are 4 px lower; on a phone
    with a home bar the menu keeps the bar's top 16 px under its tabs (`--nav-under`).
  - **CI runs it** (2026-12-05) on the sample's pages, only on the main phone, by day and at night: a red CI blocks
    the merge into `main` ([architecture.md](architecture.md#ci)). `--clock` fixes the page's clock, because
    `static/now.js` moves Now to the time it is opened. The sample is one data state; live data can still add a line
    (a warning, a longer rain text).
  - **And before each commit** (user, 2026-12-05): the git hook `scripts/pre-commit` (install once:
    `ln -sf ../../scripts/pre-commit .git/hooks/pre-commit`) runs the same check on the staged files, with the same
    sample and clocks as CI, when the commit changes an input of the site ([architecture.md](architecture.md#ci)).
    Not on local data: a commit too high on the sample passed there, and CI went red later (2026-12-14). A failed
    check stops the commit.
  - The script needs no fixed waits: it turns motion off (`prefers-reduced-motion`) and waits for the fonts and a
    drawn chart.
  - **Speed** (user, 2026-12-05: goal under 5 s): about 3 s, build included. A new browser context costs about
    0.33 s and parallel checks barely helped, so the script opens one context per phone and clock and visits the
    pages in it one by one; only Now is checked at each clock; `--build` builds while the browser starts.
- **Phone screenshots** in the README come from a local build on fresh data: snap Chromium at 390×844, scale 2, only
  the first screen, WebP quality 82 (251 KB instead of 632 KB of PNG).

### Lighthouse with snap Chromium

`chrome-launcher` cannot start the snap Chromium by itself ("waiting for dynamic debugging port"). What works: start
Chromium with `--remote-debugging-port=9333` and a `--user-data-dir` in a folder the snap Chromium may write to, then
run `npx lighthouse@12 <url> --port=9333`.

To measure on a slow network: the Chromium network emulation does not slow down requests from the service worker,
and on `127.0.0.1` it does not slow down anything. Serve the site on the machine's network address with gzip, or add
the delay in the local server.
