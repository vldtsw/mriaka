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
| **Now** (`index.html`) | Header (Kyiv, the date, and "updated HH:MM" on the right of the date's line, since 2026-12-06); temperature, icon, "feels like", today's min … max and the next rain; the next 6 hours (time, icon, temperature; no wind since 2026-12-06) with the chance of rain or snow from 15 % (tiles of the card's colour straight on the page, darker after sunset; since 2026-12-15, before a card with lighter daylight cells that looked selected); the sun (a small arc with the sun's position; a big line with the state of the sky: "Sunset in …" by day, the moon's or the sunrise's event at night; under it sunrise – sunset or the next sunrise, the day length, the moon's event and the lit %; at night the moon in its phase on the same arc); a "Tomorrow" card (min … max with a badge against today, e.g. a blue "↓ 4°", and a badge with the rain or snow and its chance, e.g. "❄ 0.8 mm · 94%", one line, since 2026-12-07; a tap opens tomorrow's hours on a faint rounded panel, 2 % ink, no line on top (sheet CC2; design canvas CB3 with the fill of CB2): a column per 3 hours with the time, the icon (the clouds on one line: icons without rain or snow are lifted 3.6 units, `CLOUD_UP_ICONS`) and the chance from 15 % as blue digits (`--color-chance`, 5.2:1; on a dry day no such line), the night 2 % more (4 % in all) from the real sunset to the sunrise of that day (`build.night_bands`, from the day's `sunrise` / `sunset` in `daily.json`; a block's own `is_day`, taken at its middle, shaded the whole 15:00 column though the sun sets at 15:53 in December; 6 % put the muted times at 4.47:1), and a temperature curve, 52 px high, with an area that fades out downwards: in the middle of each column the block's mean with a dot and its value (all alike: only the coldest and the warmest bold was tried and turned down) (the temperature of the block's first hour stood there 1.5 h late), and the line on to both edges through the real 00:00 and the next day's 00:00, with no dot or value (`build.temperature_curve`: at least 6° high, so a flat day looks flat; an axis of hours on the block edges, "00 … 24", with a point at each block's start was tried and turned down the same day); with an 18 px chevron on the right, its centre 29 px from the card's edge as the weather icon's is 30 px from the left (2026-12-14); its box overlaps the gap before it (`-ml-2`), so the badges still fit one line at 390 px); details in 2 columns (wind with a direction arrow, humidity, pressure in mm Hg with a trend arrow, clouds, rain, the UV index with its level, e.g. "1 · Low", next to the gold sun icon; it replaced the dew point on 2026-12-06) | `mart_now`, `mart_hourly`, `mart_daily` |
| **7 days** | One phone screen: one line per day (icon with the chance of rain or snow, min, a temperature bar on the week's scale, max, rain over wind, a chevron); a tap opens the day: its 3-hour blocks and a temperature curve, as on Now's Tomorrow card; under the list an hourly chart of the week (the temperature coloured by degrees with the models' range, the nights, the rain or snow of each hour; since 2026-12-07) | `mart_daily`, `mart_hourly` |
| **Months** | The 45-day outlook (EC46 + GEFS + GEM) with a strip that fades as the runs disagree; two small tables: weeks as a forecast bar over the normal, the next 6 months against SEAS5's own usual weather | `mart_extended*`, `mart_seasonal` |
| **History** | "On this day" (the station's records since 1881 as a scale, with the normal and today's forecast on it, and today among all the years as a dot plot), the trend of the 15 days around the date since 1881, the observatory's last 12 months against the official normal (moved from Months on 2026-12-04: it is the past), and warming stripes since 1881 | `mart_on_this_day`, `mart_station_daily`, `mart_this_day_by_year`, `mart_daily`, `mart_cgo_monthly`, `mart_cgo_yearly` |
| **Sources** (`sources.html`), **How it works** (`how-it-works.html`) | Full credits and licences on one phone screen (one card, a row per provider); the pipeline in 5 steps, the enabled sources and their schedule (from `config.toml`), the rules of the mean | config |

Sources and How it works are linked from the footer, not from the bottom menu. The bottom menu has the four main
pages. More History charts are planned (records, past years, wind rose, calendar heatmap, comparison of sources),
and a Map page.

### Now

- **One screen** (user, 2026-12-05): the page is as high as 7 days, 791 px at 412 px wide, day and night (the moon
  line is in the sun card day and night since 2026-12-06). Tighter vertical spacing and a one-line "Tomorrow" took it there from 861 px
  (snap Chromium, `document.documentElement.scrollHeight`, live data of 5 Dec 01:37). On a taller screen the weather
  card (`flex-1`, at most 26rem) takes the free height of the [page frame](#design-system). The icon and the text
  are two parts with `justify-evenly`, so the free height makes three equal gaps and the icon is in the middle
  between the top edge and the temperature (user, 2026-12-06; before, one group in the middle left a big empty space
  above the icon on the 412×915 app). The details rows have `py-2` (user, 2026-12-06; `py-1` before): 24 px more
  for the details, 24 px less for the weather card; the page still fits 412×839. The pill "N° warmer than usual"
  (2026-12-05) made the page 871 px by day and 889 px at night on the Pixel 7a in Chrome (412×839), so it scrolled. Fixed the same day without dropping the pill: the big temperature
  has `leading-[0.7]` (its line box was 96 px for a 67 px digit; now 67.2 px), the weather card `pt-2 pb-3` and
  `mt-2.5`, the pill `mt-2 py-0.5`, the hour cells `py-1`. Measured (Playwright, Pixel 7a preset, the clock fixed
  at 22:00 for the night): 839 px by day and at night, exactly one screen; by day the weather card takes the free
  18 px. The bigger icons (28 px hours, 40 px Tomorrow, same day) made the night page 842 px; the detail rows have
  `py-[5px]` (was 6 px), so it is 839 px again, with 3 px free at night and 21 px by day.
  The type scale and the 96 px hero icon (user, same day) made it 859 px by day and 877 px at night (+20/+38). Taken
  back: the icon has `-mt-1.5 -mb-1` (the empty edge inside the icons, measured with `getBBox` on all 11: at least
  1.65 of 24 units on top and 1.25 at the bottom with the stroke, so 6.6 and 5 px at 96 px); the weather card
  `pt-1 pb-2`, the weather line and the pill `mt-1.5`, Next hours `mt-2.5`, the sun and Tomorrow cards `py-2`, the
  details `mt-1` and rows `py-1`. Measured: the page fits 412×839 by day and at night. A 112 px icon would have been
  +36/+54 px. After the deploy the user found 96 px too big: the icon is 80 px (−17 %), with `-mt-1 -mb-1` (5.5 and
  4.2 px of empty edge at 80 px), and still fits by day and at night. The icon is centred on the whole temperature,
  the minus and "°" included (user, 2026-12-05). Two earlier versions: on the digits only, it looked shifted left on
  "0°"; on the digits and "°" with the minus hung outside the box, it looked shifted right on "−1°".
  The [scales](#scales) (2026-12-05) set the blocks 8 px apart (`page-block`; the details too, they had 4 px), the
  weather line and the pill `mt-2`, and 12 px under the hour icons for the 12 px chance (it was 11 px in 8 px; since
  2026-12-06 the chance is a badge on the icon, see 7 days «Chance of rain or snow»).
  Measured (`scripts/screens.py`, at 16:55, 22:00 and 06:50): the page fits 412×839 and 412×915.
- **The weather in words** under the big temperature only when the word says more than the icon (user, 2026-12-06):
  the 28 codes share 9 icons, so "Light snow", "Freezing rain" or "Thunderstorm with hail" stay, but "Clear",
  "Cloudy", "Snow" and the other plain words of an icon go (`ICON_SAYS_ALL` in `weather_codes.py`). The line is then
  "feels like −9°" alone; a screen reader still hears the icon's label. All in small letters, "freezing rain · feels
  like −9°" (user, 2026-12-07): a note under the number, not a sentence, as "❄ from 06:00".
- **The rain line** ("❄ from 18:00", "❄ now"): the kind is an icon, not a word (user, 2026-12-07: a picture is
  read faster than text), the same `flake` / `drop` as the Tomorrow badge (`precipitation_icon()` in `build.py`);
  a screen reader hears "snow". In the hero it has the ink colour, as all its colours (no blue passes 4.5:1 there);
  16 px, the height of the min … max digits (14 px looked like an asterisk). When no hour of the rest of today
  reaches `wet_hour_mm` but together they do, it says "❄ on and off", not "dry" (2026-12-05: the forecast of 5 Dec
  had 0.86 mm in
  24 hours, the wettest hour 0.093 mm, while the page showed 0.9 mm today and snow icons). Dry says nothing since
  2026-12-06 (user: a line that says nothing will happen was one line too many); before, it was "no rain or snow
  ahead" (no "today": its place under the temperature says it; not "until midnight": a page built at 00:02 meant the
  next midnight, 24 hours away). The line leaves out a
  phrase that only repeats the weather now above it (user, 2026-12-05); a change ("snow from 18:00", another kind)
  stays.
- **A wet hour** is ≥ `wet_hour_mm` (0.1 mm) in the model mean, the same rule as in dbt
  ([data-model.md](data-model.md#the-rules-of-the-mean)); below it the hour cell is empty, so "0.1 mm" (a rounded
  0.05) never contradicts the word "dry".
- **Pressure trend** over 3 hours: a change below 1 hPa is "steady" (our rule, `PRESSURE_STEADY_HPA` in `build.py`;
  not compared with a standard).
- **Stale data** (user, 2026-12-05): only Now shows it, as a warning icon in the top right corner of the weather
  block (its middle on the middle of the weather icon, its right edge 24 px from the page edge like the header text
  on the left); a tap opens the list of stale sources over the page (the HTML `popover`), so no page gets taller.
  The list sits right after the weather card, not inside it (see "How a colour block works" in [Colours](#colours)).
- **Sunrise and sunset** are computed with `astral` (Apache-2.0, NOAA equations), not downloaded: it is astronomy, not
  weather. They match Open-Meteo `daily=sunrise,sunset` to the minute (a test). The build computes the sun's position
  and "Sunset in …"; `static/now.js` (no library) recomputes them on open and every minute, because the page changes
  only when a run brings new data: every 20 minutes for the "now" sources, once an hour for the forecast. Without
  JavaScript the build values show.
- **The moon at night** (user, 2026-12-05: the real moon, not "the night" drawn as an arc): `astral` gives the
  moonrises and moonsets and the moon's age; the arc runs from the moon's own rise to its set, the same way as the
  sun's by day. While the moon is below the horizon it is not drawn, only "Moonrise at 04:00": a moon that waits at
  the end of the arc looked stuck. Some nights have no moon in the sky; that is true. The phase is drawn: the half
  disc on the lit side and the terminator as a half ellipse; waxing = lit on the right (the northern hemisphere).
  The picture before the night's length under the big line is the same moon in today's phase (`moon_phase_path`
  with r 5.5, in the line's colour: the lit part solid, the dark side faint; user, 2026-12-14), so the phase is seen
  also while the moon is down; it replaced a fixed crescent icon.
  `now.json` carries the events of 4 UTC dates, so `now.js` moves the moon in a page opened hours later; the phase is
  drawn at build time (it changes by less than 1 % an hour). Checked against the US Naval Observatory
  (`aa.usno.navy.mil/api/rstt/oneday`) on 5, 6, 12 and 20 Dec 2026: rise and set to the minute, the lit share within
  1–2 % (a test). `astral.moon.phase()` counts a 28-unit cycle (0 new, 14 full), not 29.53 days.
- **How the sun and the moon look** (user, 2026-12-05, from 20 drawn variants): the sun is realistic (a white-hot
  centre, a gold body, an orange edge, a soft corona) with 8 short rays that turn once in 24 s; the part of the sky
  it has passed is filled with warm light. The colour of that sky, the rays, the trail and the sun's edge follows the
  hour: `sun_state` gives `noon` (0 at sunrise and sunset, 1 at midday), the page puts it on the SVG as `--noon`, and
  `design.css` (`.sky-arc`) mixes a pink-orange "low" and a gold "noon" colour with `color-mix()`; `now.js` updates
  only `--noon` and the positions. A phone set to "reduce motion" gets still rays. The moon is cream with its dark
  side faint, five soft "seas" clipped to the lit part (not a map of the real seas: enough to read as the moon at
  14 px), and a glow of opacity 0.15 + 0.6 × lit share (a thin crescent glows little, a full moon most). The arc is
  decoration (`aria-hidden`), with the times of its two ends under it; a screen reader hears them from a hidden
  line (`#arc-said`), so the light colours on the lavender card need no contrast rule.
  **The arc sits in the middle of the card** (user, 2026-12-08, design canvas BG2, from 4 variants). The box
  (`viewBox 0 -1 96 57`) has the dashed arc and the times equally far from the card's edges: 14 px above the arc
  and 14 px under the times (ink, Playwright, Pixel 7a, at 11:45 and 22:00), like the text beside it (~15 px). To
  make room for the rays of the midday sun without a taller card (the user's rule: the block keeps its size), the
  arc is 30 units high (`ARC_RY`, 32 before), so the rays end ~4 px under the card's top edge. Before (2026-12-07
  to 12-08) the box started at the rays' end (`0 -7 96 57`), which kept the midday rays 8 px from the top but left
  the arc low whenever the sun was low: 18 px above, 8 px under the times. Rejected: a 4 or 6 px taller card (BF),
  the same box with the full arc (rays 3 px from the edge), shorter rays (BG3).
- **Stars at night** (user, 2026-12-05, from 5 drawn variants): 12 small dots and 3 four-point sparkles on the
  sun card from sunset to sunrise: dark violet while the card still shows the day strip, light (`#E9EBFA`) after the
  switch to the night strip; two sparkles twinkle (still under "reduce motion"). The moon's dark side is opaque, so a
  star never shows through the moon. `now.js` hides them by day.
  **No star behind a text** (user, 2026-12-06: a star sat on the sunrise time under the arc). Before, the places
  were shares of the card (%), and a share of the width lands on the text on some phone. Now each star belongs to the
  part it keeps clear of (`build.NIGHT_STARS`), so its place is right at build time on every phone and nothing is
  hidden in the browser: the arc's stars are in the arc's own units (the arc is 96 px everywhere; its times are in the
  bottom 12 units), the text's stars count from the text's edges (above or under it; a phone with larger text moves
  them with it), and the stars on the right are in a layer after the text that takes only the width the text leaves,
  its first 8 px cut off, so on a narrow phone a star that would come near the text is not drawn (13 of 15 on a
  360 px phone). Checked with Playwright on the 9 phones of `scripts/screens.py` at 12:00, 18:00, 04:00, 07:00 and
  with the widest texts of a year ("Sunrise in 15 h 59 min", "12 h 59 min" twice): no star within 2 px of a text.
  `tests/test_build.py` checks the places against the arc's times and the text.
- **The big line of the sun card is the state of the sky** (user, 2026-12-06; `build.sky_lines`, the same rule in
  `now.js`). Before, it was always today's "07:43 – 15:54": at 16:11 that was a day that had ended, and with no
  label the user could not tell what the two times were. Now:

  | Moment | Big line | Under the arc |
  |---|---|---|
  | Day | "Sunset in 3 h 54 min" | sunrise and sunset, "07:43 … 15:54" |
  | Night, the moon's pass begins ≥ 1 h before the sunrise | the event that comes first: "Moonrise at 03:40", "Moonset in 2 h 10 min", or "Sunrise in 2 h 10 min" when the moon sets after the sunrise | the moon's rise and set, "03:40 … 13:10" |
  | Night, otherwise | "Sunrise in 9 h 20 min" | the coming day's sunrise and sunset |

  **The moon counts only from an hour before the sunrise, and the big line is the first event** (2026-12-08,
  `MOON_LEAD_MIN`). Before, any moon that rose before the sun took the card: on 8 Dec the moon rose at 07:37 and
  the sun at 07:46, so the card said "Moonrise at 07:37" over an empty arc all night, and a moon that set by day
  (e.g. at 11:31) stood as "Moonset at 11:31" above a sunrise four hours earlier. Counted over the nights of 2027 in
  Kyiv (astral, a 10-minute step), the sunrise was on the card only 27 % of the night time; half of the time with
  the moon up, the moon set after the sunrise. Now a moon whose pass begins less than an hour before the sunrise
  is not drawn and the arc stays the sun's; the moon's event is the big line only when it comes before the sunrise.
  Then the sunrise is not lost: a small muted line under the big one says "Sunrise in 4 h 44 min" (design canvas
  BI2, 2026-12-08; a clock time and a larger line were the other variants). The card keeps its height: with this
  line the 2 px gap above the lengths goes, so the three lines (24 + 16 + 16 px) fit the arc's 57 px. The sunrise
  line is drawn 1.5 px up (`-translate-y-[1.5px]`, the others stay), so the empty rows between the letters of
  the three lines are equal (user, 2026-12-14; icons and stars left out, a gap counted with the 14 px icons looked
  wrong): 10.3 and 6.9 px before, 8.8 and 8.4 px now (Pixel 7a app). `relative -top-*` moved the text only in
  whole steps of about 1.1 px (1 px gave 9.1 / 8.0, 2 px 8.0 / 9.1); a transform is not snapped.

  Under the big line, day and night alike: the day's and the night's length, each with a picture,
  "☀ 8 h 11 min ☾ 15 h 50 min" (design canvas rounds AE–AJ, user 2026-12-06: AH4 with the times of AJ1). At night
  the day is the coming one and the night the current one. Rejected on the way: three lines with the moon's event and
  lit share (a third line with only "3 % lit" looked unfinished), second lines in words ("Sunrise 07:43 · Sunset
  15:54": too long or not clear at once), only the day's length (odd without the night's), and the sun's times under
  the arc at night (the arc shows the moon then: the user asked why its times were the sun's). The lit share is not
  shown in words any more: the moon on the arc shows its phase. A night's length comes from astral, sunset to the
  next sunrise (`night_length_min`, and `last_night_length_min` before the sunrise), not 24 h minus a day: in December
  each day is about a minute shorter than the one before.

  The sun's events are always a countdown; the moon's are a countdown up to 3 hours, then the clock time
  (`MOON_COUNTDOWN_MAX_MIN`, given to `now.js` as `data-moon-countdown`): "Moonrise in 14 h 17 min" was hard to read.
  The moon is drawn on the arc only at night, when the arc is the moon's. This replaced the rule "at night the line whose event comes first is on
  top" (`.moon-first`, 2026-12-05): the big line now says what comes first.
- **Tomorrow is one line** (design canvas AO4, user 2026-12-07): the 28 px icon (the size of the hour cells),
  "Tomorrow" (14 px, not bold), the range and two badges. With two lines (the badges on the second) the card looked
  half empty beside the sun card. On a 360 px phone the badges wrap under the range, in their own flex box, not
  under the icon (checked with `scripts/screens.py`). The page is 5 px lower on a 360 px phone than with two lines.
  The temperatures no longer start under the sun card's times (the 112 px column of 2026-12-05 is gone): the one
  line needs the width. Rejected on the canvas (rounds AN and AO): a weather word before the badges, the badges at
  the right edge, bigger numbers, a dark card, tomorrow's hours in a row, a temperature curve, a range bar, the
  chance with the number of models. No wind (user, 2026-12-06). The comparison with today uses the highest
  temperatures as the page shows them (whole degrees), so the badge agrees with the numbers.
- **Tomorrow's badges** (design canvas AK3 and AM3, user 2026-12-07; they replaced "4° warmer than today" and
  "· snow about 0.8 mm"): after the range a round badge with a red arrow up or a blue arrow down and the degrees
  against today, or a grey "±0°" when the same (design canvas AQ2, user 2026-12-07: "= today" read badly,
  and at 412 px its width pushed the next badge to a second line); then a light-blue badge with a snowflake (snow) or a drop (rain,
  freezing rain, or "rain or snow" when the code has no kind), the amount and the chance ("0.8 mm · 94%", the
  chance from 15 % as on the hours; `now.json` `tomorrow.precipitation_probability_pct` from `mart_daily`, since
  2026-12-07), or a grey "dry". A day with no amount but a chance from 15 % (the models' mean rounds to 0) shows the
  drop and the chance alone: "dry" would contradict it. The word of the kind
  and "warmer / colder than today" stay for a screen reader (`aria-label` on the icon, `sr-only`). `.pill` in
  design.css: a 14–16 % tint of the scale colour behind the block's dark warm or cold text (6.8:1 and more); the
  icon has its own shade, `--color-mark-warm` `#d94a1c` and `--color-mark-cold` `#3f6ff0`, because the scale's red
  `#e8582a` is only 2.8:1 on its own tint (a shape needs 3:1; `tests/test_design.py`). Rejected on the canvas: the
  arrow on the second line with "vs today" (AK1) or "4° warmer" (AK4), the arrow without a badge (AK2); for the
  rain or snow, an icon without a badge (AM1), the rain gauge (AM2) and 1 to 3 icons by the amount (AM4).

### 7 days

- **One screen** (user, 2026-12-04): a day is one line (min 44 px), and the page has no footnote. An opened day
  shows its hours as on Now's Tomorrow card (macro `day_curve`, user 2026-12-14): a column per 3-hour block (time,
  20 px icon, the chance from 15 % under it) and the temperature curve, on the list's own lavender (no panel; the
  night 3 %: 2 % + 2 % put the muted times at 4.49:1), with the blues of that block (`--color-chance` #2b47b8,
  `--color-curve` #3558d8: the paper's are 3.74:1 and 2.79:1 on lavender). The next day gives the curve its 24:00;
  the last day ends in its last column. No number of models any more (user, 2026-12-14; it replaced the dark strip
  and "7 models" of the same morning). A block's chance is the max of its hours (`hour_blocks`).
  A day line keeps its place when a day opens (user, 2026-12-14): the lines share the free height, and an opened
  day changed that share, so every line shrank and the tapped one jumped 11 px up (Pixel 7a app, 52.6 → 44 px). A
  small script in `7-days.html.j2` fixes every line at its height at the first tap (all measured first, then
  `flex: none` + the head's `min-height`, in CSS px: divided by the zoom of a wide window) and opens a day itself,
  keeping only the space above its row. Measured over 8 taps on 3 days (Pixel 7a app and a zoomed 1280×1400
  window): the tapped row moved 0.0 px, and the heights at the end were those at the start.
  The chart is 8rem at least on a short screen (`short:`, the iPhone 16 app was 26 px too high, now fits). The list and the
  chart card share the free height of the [page frame](#design-system) about 65 / 35 (user, 2026-12-07: a taller
  list, a lower chart; `flex-[65]` and `flex-[35]`, each day line `flex-1` with its row in the middle), so there is
  no empty band under the footer: the chart at least 10rem (12rem until 2026-12-07), the card at most 24rem (22rem
  until 2026-12-06: the smaller footer and header then left a 6 px band on a 412×915 phone); `static/charts.js`
  redraws it on a resize. Measured on the Pixel 7a app (412×915): the list 464 px, the chart card 270 px; the
  phones that scrolled before scroll 32 px less (the lower chart minimum), the Galaxy S24 and iPhone 17 Pro Max
  now fit.
- **Hourly chart under the list** (user, 2026-12-07, design canvas rounds AI and AL: AL2). The daily chart (min and
  max lines with the models' bands, rain per day) said the same as the day lines, which are easier to read. The
  chart now shows what a line cannot: every hour from the current one to the end of the last day
  (`hourly_chart` in `export.py`, from `mart_hourly`). The line is coloured by degrees as the day's bar (blue
  `cold` below 0 °C, orange `warm` above, white at 0 °C, mixed between ±0.75 °C); the site's ECharts build has no
  visualMap (`scripts/echarts_entry.js`), so it is a vertical gradient over the line's own range
  (`degree_colours`). The range of the models is a faint band (10 %), the nights (sunset to sunrise, `is_daylight`
  at the middle of the hour) darker areas (35 %), the rain or snow of each hour aqua bars (`rain`) on a second y
  axis of at least 2 mm. The legend says only "°C" and "precip. mm" (no keys for the band, the nights or the
  colours). The x axis carries the day's number in the middle of its hours (a day with fewer than 8 hours shown
  gets none); "Mon 7" collided at 412 px with 8 days. The hours are Kyiv clock categories ("Mon 7, 15:00", the
  tooltip's title), not an ECharts time axis, which uses the browser's clock; the night areas use hour indexes,
  as 03:00 is twice in the last night of October. The variant without the band (AL3) narrowed the
  y axis to the line, so a 2° swing looked big. The list is above the chart: the day lines are the main
  information.
- **Columns of a day line** (user, 2026-12-05): min, a temperature bar, max. min and max are fixed columns, the
  same on every line: 28 px, or 36 px ("−10°", measured) when a value of the week shows two digits
  (`two_digit_temperatures` in `daily.json`). The lowest is right-aligned before the bar, the highest left-aligned
  after it. A highest value ≥ 0 keeps an invisible minus in front, so its first digit lines up with the digits of
  "−4°", not with the minus. Every other column is as wide as its widest text (measured: "Mon 28" 49.5 px in the
  label, 14 px and 400 since 2026-12-14, user: as "Tomorrow" on Now, the temperatures lead); below 380 px the gaps are 4 px. Rain or snow over the wind in one 52 px column, 12 px, centred,
  4 px after the max (design sheet CE, CE3, user 2026-12-14): it gives Now's 18 px chevron its place at the end of
  the line (a tap on a day was not seen, and the hint was only in the ⓘ card) and the bar more width than the two
  columns did. The two lines are 14 px high, so a line stays 44 px. A day without hours keeps the chevron's place
  (an invisible one), so its columns stay in line. Turned down in the same sheet: the bar 22 px shorter (CE1),
  6 px gaps (CE2), the wind without "m/s" (CE4), the chevron on a circle (CE5); before them, in sheet CD, a hint
  in the head and lines as tiles.
- **Temperature bar** (user, 2026-12-05, from 3 rounds of variants on the design canvas: R2 layout, C5 colours,
  G5 gradient). It replaced the "…" between min and max. The grey track is the week, from its lowest min to its
  highest max; the coloured part is the day's min … max (`temperature_bar` in `export_common.py`: left and width in %, as
  `scale_part` on History). The colour says the degrees: the frost blue of the lavender block below 0 °C and its
  warm brown above, lighter near 0 °C, the two mixed between −0.75 and +0.75 °C, the full colour from ±5.75 °C on
  (`BAR_STOPS_C`; the colours `--color-bar-*` in `design.css`, each ≥ 3:1 on lavender, WCAG 1.4.11, in
  `tests/test_design.py`). The export puts the stops in % of each day's own bar, so the same °C has the same colour
  on every line. One bright blue for the bar (`#3f6ff0`, the History scale) was rejected: it was a second blue next
  to the frost numbers, and 2.8:1 on lavender. The bar is `aria-hidden`: the numbers say the same. Measured
  (`screens.py 7-days`): the page height is the same as with "…" on all 10 phones; the bar is 64 px on the
  Pixel 7a and 28 px at 360 px, computed from the column widths (48 and 12 px in a week with two-digit values).
  Months' "Week by week" has a bar since 2026-12-05, instead of the difference from the normal ("+1.2°"): the
  week's mean daily low and high (`mart_extended_weekly`), in a column that takes the table's free width; the paper
  block has the same four bar colours, ≥ 3:1 on it too. **Since 2026-12-07 (design canvas AV) it is drawn over the
  normal and has no grey track** (`temperature_range` with `normal`, `_macros.html.j2`): the user read the track,
  which ended at the numbers, as the normal, and "−5°" as its end. Now a light band (`.normal-band`, the row's text
  colour at 16 %) is the week's 1991–2020 normal and the forecast bar lies on it, both on one scale that takes in
  the normals too. The numbers stay in their columns, aligned on every row, and there is no key (user, 2026-12-07:
  AV2's numbers at the bar's ends and its key were dropped). The normal comes from the mart's differences
  (forecast − `anomaly_temperature_min_c` / `_max_c`, `export_months.weeks_json`). Head: "Temperature".
  `temperature_bar` and `two_digit_temperatures` are in `export_common.py`.
  "Next 6 months" keeps "+1.3° warmer": SEAS5 gives only anomalies, no monthly low and high; its column is centred.
  Both tables say "Precip." ("Precip. (norm)" in Week by week, `whitespace-nowrap`: "(normal)" wrapped to a second
  line on the Pixel 7a; the note under the table says "Norm: …"; the cells say "8 mm (11)"), as 7 days and Now
  (user, 2026-12-05).
- **Rain on a day:** "in N of M models" counts the models with ≥ 1 mm; a dry day says "dry" and has no "in 0 of M".
  In the list "dry" has the size, weight and colour of the amounts (user, 2026-12-05: a quieter "dry" stood out).
  The models' range is not shown when there is only one source.
- **Chance of rain or snow** (user, 2026-12-05): under the day's icon, "42%", only from 15 % on
  (`PROBABILITY_MIN_PCT` in `export.py`). Since 2026-12-14 (user: "as on Now") it is Now's aqua badge on the top right
  corner of the icon (macro `chance`). In the 28 px icon column it covered "−10°" by 6 px (Pixel 7a) and 10 px
  (360 px), so the column is 40 px with the icon on its left: 6 px to the temperature, 2 px on a 360 px phone. The
  3-hour blocks of an opened day show the badge in its own line under the icon
  (`.in-flow`): a 20 px icon in a 43 px column has no room for the corner. On the lavender list the badge's ring is
  lavender. The badge is `absolute`, so the line keeps its 44 px and the icon its centre.
  Now's Next hours show it too (2026-12-05): the hour's chance (`mart_hourly.precipitation_probability_pct`, the
  mean of the models that have it, by the same hour as the rain), from the same 15 %. Since 2026-12-06 (design
  canvas, rounds X and Y, Y1; user) it is a badge on the top right corner of the icon: navy 12 px digits on aqua
  `--color-rain` #4fd1e8 (9.5:1; the aqua is 7.6:1 on a day cell, 8.7:1 on a night cell), with a 2 px ring in the
  cell's colour (`.chance-badge`). Before, it was a line under the icon that every cell kept (12 px, `mb-3`), so the
  cells stay equal: without rain or snow it was an empty band in every cell, and its pale blue was the blue of the
  temperatures below 0°. A badge on the bottom corner (X2) seemed to press on the temperature. The cells are now
  12 px lower (no `mb-3`); measured with `screens.py index`: the Pixel 7a and the laptop fit. `tests/test_design.py` checks the badge's contrast and that its colour is not `--color-cold`.
  Since 2026-12-08 (design canvas, round BL, BL1; user): 10 px digits, a 1.5 px ring, 2 px below the icon's top. At
  12 px and 5 px above the icon the badge covered the hour above it. 10 px is the only text under the 12 px of the
  type scale (with the chance digits of the hours curve, the same 10 px since 2026-12-14, user): it is a short
  number, not a line of text. Rejected: a plain number without a pill (BL2; "36%"
  touched the cell's edge), a pill on the bottom corner (BL3, as X2), and a line under the temperature (BL4, BL5:
  the strip 14 px taller).
- **Hour blocks:** 8 blocks of 3 hours (00, 03 … 21 Kyiv) in a `<details>` element, no JavaScript. A block shows the
  temperature of its first hour (and in `daily.json` also the mean of its hours, `temperature_mean_c`, for the
  curve), the rain sum, the most severe code, and day or night at its middle; each day also has its `sunrise` and
  `sunset` (the night tint of the curve). Today starts
  with the block that contains "now".

### Months

- One chart (the 45 days) and two tables whose header says the reference, so a cell is only "+1.2°" or "+2 mm"
  (user, 2026-12-04: less text, fewer charts); no SEAS5 bar chart, because it repeated the table.
- "Near normal" = a rounded difference below 0.5° (our rule, `NEAR_NORMAL_C` in `export_common.py`).
- **The 45-day card is the coloured header of its chart** (design round BU1, user 2026-12-08: the two looked cut
  apart): one block, the card's bottom corners and the chart card's top corners square, no gap. The big line and the
  colour say the 45 days against the normal, in three steps of the Now colours (`step-usual`, `step-colder`,
  `step-warmer`): Now cuts one day at the 10/30/70/90 % points of 30 years, and a mean of 45 days swings far less, so
  those cuts would call it usual nearly always. The small line adds the 45 days against today (the user asked for
  "against now"): whole degrees, today = the first day of the same ensemble. Against today is not the colour,
  because in winter it says "colder" most days (on 2026-12-08: today −0.9 °C, the 45 days −2.9 °C, while the normal
  itself falls by 2.6 °C in those 45 days), and the colours mean "against the normal" on Now.
- The y axis of the 45-day chart is the shortest of the steps 2, 4, 5 and 10 with at most 6 gaps
  (`temperature_scale`; on 2026-12-08 step 5 made −10.1…1.3 °C an axis of −15…5, half of the plot empty).
- Every week says its number of models ("3 models", small and muted: not the main information; user, 2026-12-05).
- Only future days, weeks and months. The legend is HTML, visible without JavaScript, inside the chart card.
- **How sure, not how wide** (design round BT1, user 2026-12-08): the 45-day chart has no band from the coldest to the
  warmest run any more. That band was the minimum of the nights to the maximum of the days of 103 runs (EC46 51,
  GEFS 31, GEM 21): on 19 Dec it went from −26.6 to +10.9 °C around mean lines of −5.3 and −0.7, it hid the lines,
  and it read as "it could be −27". Now a thin strip under the plot (`export_months.outlook_chart`, a second ECharts
  grid on the same days) is full `sec` colour while the spread is at most 15 °C and fades to 12 % from 35 °C (the
  spread was 10–15 °C in the first days and 30–40 °C after the third week). The spread is smoothed over 5 days (it
  jumps by up to 10 °C from day to day, and a raw strip flickered) and kept as a running maximum: a forecast does not
  get surer further ahead. The key: a gradient "sure → unsure". The strip grid gets an invisible y label as wide as
  the plot's widest, so both start at the same x; for that the plot's y scale (step 2, 5 or 10) is set in Python.
- The day labels of this chart are "07.12" (user 2026-12-08), not "7 Dec": six weeks of days need short labels.

### History

- **Text** (user, 2026-12-04: nothing folded, the range next to each block): no `<details>`; each section header has
  the range of its data on the right (on this day: the first and last year of the station for the day; months: their months; not the stripes, whose title says the first year and whose
  chart shows the rest) then one takeaway sentence above the chart, and no line under the title (user, 2026-12-07: the page had about
  14 lines of small text; how the numbers are made is in the ⓘ card of each section, see «Charts»). No "updated" time in the header
  (the page changes once a day; only the date). Why the records come from the station alone is in
  [data-model.md](data-model.md).
- **Records block** (user, 2026-12-04, from 5 variants): one card with a scale from the record low (left, 0 %) to the
  record high (right, 100 %), a cold → warm gradient; the day's normal min … max is a band on it and today's forecast
  (`mart_daily`, the 7 days numbers) a frame. The export computes the positions in % (`scale_part`, a value beyond a
  record stays at the end), so the template only writes `left`/`width`; without a forecast row for today the frame is
  left out. The keys under the scale are centred, as under every chart, and the record numbers are `text-lg`
  (2026-12-07). The wettest day is the last line of the card.
- **Today among the years** (user, 2026-12-05, from 4 variants): under the card, a dot plot of the calendar day's mean
  temperature ((min + max) / 2, `mart_station_daily`) in every past year with both values, in 1 °C columns that start at
  the day's normal (2026-12-07), so a column is all warm (above the normal) or all cold (below); a vertical accent line at today's forecast mean; a tap on a dot shows
  "1927: −13.5°". A dot chart of every year's max and min hid the story in noise (on 5 Dec the day's max goes from
  −13.5° to +14.0°). The sentence above the chart says "Today is warmer than N % of the years since 1881"
  (`place.warmer_than_pct` in `history.json`: the share of years with a strictly colder mean; "every year" at 0 and
  100 %); under the chart the key "colder than normal", "warmer than normal" (2026-12-07: an orange dot
  below 0° read as a mistake). The chart labels the today line "today" itself. The dots are a `line`
  series with a 0-width line: the ECharts build has no scatter chart.
- **15 days around this day** (2026-12-05): its own section after "On this day", with the years on the right and
  one sentence: "Warmer by 0.1° every 10 years since 1881", or "…, but the years differ so much that this can be
  chance" when the 95 % range of the trend reaches zero (the data and its decisions:
  [data-model.md](data-model.md)). An `h-48` chart: one neutral dot (`sec`) per year, a warm trend line, all years
  at once with no zoom. The labels: the first and the last year at the ends of the plot, as under the stripes, and
  every 40th year between them, none closer than 15 years to an end (`trend_labels`; user, 2026-12-05: "2020"
  centred 4 years before the end stuck out past the plot, so the plot ended 20 px from the card's edge). The dots need
  `showAllSymbol: true`: on a category axis ECharts hides symbols that would touch, and on a phone it drew only
  every 20th year. A year without a value is a gap; the trend line runs through it. HTML legend: "one year",
  "trend". Without a trend (fewer than 3 years) the section is left out.
- **No block of daily anomalies** since 2026-12-14 (user: "not useful"): it had the mean anomaly of the last 7, 30
  and 365 days and a bar per day of the last year, but it told the story of "The last 12 months" with more noise,
  and it ended a few days back (the archives are late). The dbt model `mart_history_daily` went with it: nothing
  else read it.
- **The last 12 months:** each bar carries its number (above a warm bar, below a cold one); no table, because it only
  repeated the chart (user, 2026-12-04).
  The sentence counts only the warmer months ("8 of 12 months warmer than the 1991–2020 normal"): the bars show the
  warmest and the coldest. No source line under the chart (2026-12-07): the ЦГО terms ask for a link to the source,
  so it is in the chart's ⓘ card (as for the stripes) and on the Sources page ([sources.md](sources.md)).
- **Warming stripes** (Ed Hawkins' design, showyourstripes.info): one stripe per year, 1881 to the last full year;
  the 8 classes of ColorBrewer RdBu on a scale of ±2.6 standard deviations of the yearly anomalies (the same as
  showyourstripes.info; ±3.2 °C now); a year without a value has no stripe. One full-height bar series and an
  invisible line series with the anomaly, so the tooltip can say "2024: +2.4° from normal". The sentence is only "The N
  warmest years are all since Y" (2026-12-07; the stripes show the warmest and the coldest year); it counts them
  without cutting through a tie (ЦГО has three years at +0.6°), so N can be below 10.

### Sources and How it works

- The headers have no date: these pages do not change with the data (user, 2026-12-05).
- The link to the code is only on How it works, not in the footer and not on Sources (user, 2026-12-05).
- Sources is one card that takes the free height of the screen (each row gets an equal share, its text in the
  middle, so no row looks stretched; at most 50rem). The note "The site averages these sources and changes nothing else." (round BQ1) is under the card, not in it
  (user, 2026-12-08: it is about all the sources, not one more row). CGO has no standard licence, only a line in its
  site footer: its label is "Terms of use", a link to its site (design round BO2, user 2026-12-08).
- How it works, "The rules of the mean" (design rounds BP, BR, BS; user 2026-12-08: five long sentences were a wall
  of text): rows of one card, as the pipeline's steps (tiles two in a row until 2026-12-14, when every section
  became one card with its title), each with a gold line icon (`ICON_SIZE.detail`), a title and one short line;
  History is the last row, with a timeline across the whole row of when each source starts (1881 Kyiv weather station, NOAA's "KIEV", WMO
  33345; 1940 ERA5; 1981 NASA POWER). The longer reasons stay in [data-model.md](data-model.md).
- How it works, the top (user, 2026-12-08: the long step texts were hard to read): a gold card with four numbers
  (sources, minutes between runs, minutes per run, servers; centred, so it is marked `data-centred` and the phone
  check skips the 16 px line for it) and the five pipeline steps, each with a gold line icon, a short title, one
  sentence and one fact on the right. **No number on the page is typed in** (user, 2026-12-08): the sources, paces,
  run interval, first year (the oldest `start_date`) and dbt layers (the folders of `dbt/models`) are counted in
  `site_context`; the others are measured by the run (`build.py` `MEASURED`): the time to make the pages
  (`build_site`), and after the CSS (`python -m mriaka.build --measure`, the last pipeline step) the gzipped CSS,
  the site size without the dbt docs and the run time since the first step of the job (`RUN_STARTED_AT`; "…" in a
  local build and in CI).
- Attribution is data, not template text: each `[providers.*]` in `config.toml` has `name`, `home`, `licence`,
  `licence_url`, `credit` and `short`.

## Design

### Layout and text

- **Layout:** one column, a bottom navigation bar, touch targets of at least 44 px, chart tooltips on tap, chart zoom
  with two fingers (`dataZoom` inside, no slider), except the History charts that show all their data at once.
- **A bigger screen shows the phone, bigger** (2026-12-05). The one-screen pages give the free height to one block,
  capped (`max-h-*`) so that a tall window gets no huge block; on a screen taller than the Pixel 7a that left an empty
  band above the footer: in a 1920×1080 laptop window 80 px on Now and 145 px on 7 days, on the Galaxy A55
  (480×1040) 40 and 105 px (the footer's own 12 px not counted). Now the page is laid out at most as big as the
  Pixel 7a screen (412×839) and drawn bigger with CSS `zoom` = min(height / 839, width / 412), never below 1: the
  laptop window 1.29, the A55 1.165, the Pixel 9 Pro XL 1.087; the Pixel 7a and every smaller phone keep 1. An inline
  script in `<head>` (`templates/base.html.j2`) sets `--zoom` before the first paint; `design.css` sets
  `html { zoom }` and divides the frame's `100svh` by the zoom (Chromium zooms `svh` too). Result: the Pixel 7a
  layout, bigger, the footer 8 px × zoom under the last block. Charts: under the zoom Chromium gives `offsetX` in
  screen pixels (measured: 100 on a canvas 400 px wide in the layout, 515 px on the screen), so the tooltip named
  the next day; `static/charts.js` sets the pointer position again in the chart's pixels before ECharts reads it,
  and draws the canvas with `devicePixelRatio × zoom`, so it is sharp. Checked in Chromium: the mouse (zoom 1, 1.29,
  1.43) and a tap (A55, Pixel 9 Pro XL, Pixel 7a) name the right day. Not checked: Firefox and Safari (a big iPhone
  as an installed app is taller than 839 px and gets a zoom), a two-finger zoom of a chart under the page zoom.
- **Links are underlined** (WCAG 1.4.1: colour alone must not mark a link), the footer's too (design canvas round BM,
  BM1, user 2026-12-08: without it they did not look like links); only the menu, with its icons, is not. The footer
  does not link the page that is open: Sources and How it works show their own name as plain text
  (`aria-current="page"`), as the menu marks its open tab (`page_file`, `build.render`).
- **Number font:** Space Grotesk (OFL), served from the site (Latin subset, 22 KB, `font-display: swap`, preload), not
  from Google Fonts: one origin, nothing sent to a third party. The big temperature of Now: Inter Tight (OFL), only
  weight 200 and only the signs of a temperature (digits, minus, "°", 2 KB; made with fontTools from the variable
  font: `instancer` at wght 200, then `subset`). Text uses the phone's system font.
- **Units:** °C, mm, pressure in mm Hg (user, 2026-12-06; the data stays in hPa, `build.pressure_text`), wind in m/s. The wind arrow shows where the wind goes (direction "from" + 180°); the text
  says where it comes from (NW, 8 points).
- **Footer:** one line, the links to Sources and How it works. Every provider is credited on Sources; the footer
  had a second line with the short names of all providers until 2026-12-06 (user: it repeated Sources). The same
  gap above and below (user, 2026-12-07): on Now, 11 px from the line under the last details row (the row has its
  line again) to the letters, and 11 px from the letters to the menu's top line, measured in pixel rows of the
  Pixel 7a shot (Chromium). The letters sit low in their line box (`my-2` gave 11 and 13 px), so the footer has
  `mt-2` and `mb-1 pb-0.5` (13 and 13 px until the user asked for about 15 % less). The eye counts a link's
  underline as the footer's bottom: with the underline and the same margins it sat 9 px above the menu, and the gap
  above looked bigger (2026-12-07; the underline was cut then). Since the underline came back (2026-12-08, BM1) the
  bottom has 4 px more, `mb-2 pb-0.5`, so the gap is counted from the underline.
- **Page header:** 8 px above the title (`pt-2`; 16 px until 2026-12-06, user: too much free space at the top).

### Colours

- **Palette** (user, 2026-12-15): a graphite page `#17191D` with graphite cards `#25282E`, no hue, so blue is left
  for what it means (cold, rain and snow, the sky). A gold accent `#F2B632`; the colour blocks: the sun on a
  lavender card (`#CBC8FD`), Tomorrow on a paper card (`#F9F9F7`), the main gold-to-coral block (`#F2B632` →
  `#FF7A59`) on Months and How it works; the text on them is a dark plum ink `#2A0A1E`.
- **The weather block of Now is the sky of the weather now** over a drawing of Kyiv (a hill, a small church, a church
  with three domes, the Lavra bell tower; user, 2026-12-14). `build.weather_sky` maps the weather icon and
  the hour to one of 11 skies (`.sky-w-*` in `design.css`, two colours each, top and bottom): by day clear blue,
  partly cloudy blue-grey, cloudy and snow pearl grey, rain a darker grey, fog milky, a thunderstorm dark; at night a
  dark blue clear sky, a grey cloudy one. A light sky has a dark ink text (`surface-sky`), a dark one white text
  (`surface-sky-dark`); the city takes three colours from the sky, its windows lit only on a dark sky. The
  temperature is centred, Inter Tight 200 at 128 px (`.hero-temp`); the weather icon is 22 px, in the line under it
  (2026-12-15; not over the number: it made the page taller than the Pixel 7a). A test checks every text colour on both colours of every sky the codes can give.
- **The pill "3° colder than usual" keeps the colour of today against the normal** (user, 2026-12-05): today's mean
  ((min + max) / 2) minus the 1991–2020 normal mean of the date, cut into 5 steps at the 10/30/70/90 % points of that
  difference on the same dates (±7 days) of 30 years (`mart_normals`, see [data-model.md](data-model.md)). Much
  colder `#B4CCFF → #7E9CF2`, colder `#DCE8FF → #A8C2F5`, usual sand `#F4ECDD → #E2D2BA`, warmer
  `#F8D766 → #F2B632`, much warmer the gold → coral of `surface-main`. A baseline of the date, not of the season: a
  whole winter of blue would say nothing. The step colours a dot in the pill (the pill carries the step's class,
  2026-12-15) and a week of Months. The words: "3° colder
  than usual", "As usual" when the rounded difference is 0; no date (user, 2026-12-06). The step sets the two
  gradient colours (`.step-*` in `design.css`, `build.anomaly_step`); the text colours stay, but for the muted one of
  the two cold steps (user, 2026-12-06): the block's wine red `#59232b` read red on blue, so colder takes slate blue
  `#34436B` and much colder `#2C3554`. A test checks every text colour of a step on both ends. Without a normal: no
  pill.
- **The Tomorrow card takes a tint of tomorrow against today** (user, 2026-12-15): warm paper `#FAE3CF` when
  tomorrow's max is 2° or more above today's, cold paper `#DFE8F9` when 2° or more below, plain paper for 0 or 1°
  (`build.tomorrow_tint`; the badge "↑ 1°" already says a small change). The tint replaces the paper colour, so the
  badges and the opened hours stay on it; the muted text and the chance digits are darker there (`#66525D`,
  `#2B47B8`), because the paper's ones are only 4.5:1 on plain paper. A test checks them on both tints.
- **The sun card's background follows the hour** (user, 2026-12-05). Two gradient strips, each 4 times as wide as
  the card; the card shows the quarter around "now" (`background-size: 400%`, the position from `--day-pos` /
  `--night-pos`). The day strip runs dawn (rose `#E7B9D9`) → sunrise (peach) → golden hour end → midday (lavender
  `#CBC8FD`) → golden hour start → sunset (peach) → dusk (rose); the night strip dusk (indigo `#4E4AA0`) → midnight
  (darkest `#1E2556`) → dawn (violet `#5A4592`), with a rose glow at the bottom that is strongest at dusk and dawn and
  gone at midnight. `sun.sky_marks` computes the points (astral: dawn and dusk at −6°, nautical at −12°, the golden
  hour at +6°) from the night before today to the next sunrise; `build.sky_state` and `now.js` only interpolate
  between them, every minute. **The switch is one moment** in the middle of the blue hour (on 5 Dec 16:54 and
  06:42): the text is ink by day and white at night, and no colour lets both reach 4.5:1, so a slow crossfade left
  the text below 4.5:1 for about 13 minutes a day (measured per minute); one moment leaves 0. The night is a layer
  over the day (`::before`) that fades in 2 s (a gradient itself cannot fade); "reduce motion" switches at once. A
  test checks the text on every colour of both strips, also under the glow.
- **The card opens in the state of the moment** (user, 2026-12-05: a page built by day and opened after sunset faded
  from day to night for 2 s on every open, and in the fade the text was dark on the night sky). The fade is only for
  a change while the page is open: the card starts with `sky-instant` (no transitions), `now.js` is loaded right
  after the card without `defer`, sets the state and removes the class two frames later. Measured in Chromium with
  `now.js` held back 0.8 s: before, 52 transitions ran for 2 s after the script (night layer 1 → 0.2 in 1 s); now 0,
  and the card has the state of the moment from `DOMContentLoaded` on.
- **Colour blocks on every page** (user, 2026-12-05: "the Now colours on the other pages too"). The first block of a
  page is the main one; charts stay on the dark cards, because their colours are made for a dark background.
  7 days: the day list `surface-second`, today marked only by its label "Today" (no bold since 2026-12-14, user), the
  hours of an opened day (macro `day_curve`) on the lavender itself. Months: the 45-day summary `surface-main`, Week by week
  `surface-third`, Next 6 months `surface-second`. History: On this day `surface-second` and the 7/30/365-day tiles
  `surface-third`, not the gradient, because on gold and coral the cold and warm colours become ink and the record
  scale needs them; on lavender the scale is a vivid blue → orange, the normal a white band and today an indigo frame (`#2e2696`, the frost numbers of the block; navy until 2026-12-05, user: it looked black)
  (a test keeps the two marks at least 1.5:1 apart). How it works: the intro `surface-main`. Sources:
  `surface-third`.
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

- **The whole look in one file** (2026-12-05, the user wants to keep changing it): `src/mriaka/styles/design.css`,
  in three levels, like constants, classes and modifiers:
  1. tokens (`@theme`): every colour, the fonts, the spacing roles, the corners and the rules of the text (the
     table in [Scales](#scales)); Tailwind makes `bg-card`, `text-muted`, `mx-gutter`, `rounded-chip` from them, and
     `charts.py` reads the dark colours from the same block (`COLOURS`), so the charts follow a new palette with no
     code change;
  2. components: `page-frame`, `nav-bar`, `page-block`, `section`, `card`, `section-title`, `note`, `chart-caption`,
     `legend`, `normal-band`, `rows` (items divided by thin lines), `data-table`, `hour-cell`, `chance-badge`, `pill`
     (`pill-warm`, `pill-cold`, `pill-plain`), `step-pill`, the hours curve of a day (`curve-panel` and its `curve-*`
     parts), the drawings of Now (`sky-arc`, `sky-card` with
     `sky-day`, `sky-night`, `sky-instant`), and the utilities `num` and `text-body`; the templates write
     `class="card"`, and Tailwind classes next to it still win (`card py-1`). The shapes that need markup too are
     macros in `_macros.html.j2`: `page_header`, `section_head`, `chart`, `legend_key`, `hour_cell`, `day_curve` (the hours
     curve: Now's Tomorrow card and an opened day of 7 days), `chance`, `table_head`, `temperature_range`, `provider_link`; the popovers: `popover_card` (the shell),
     `warnings_button` + `warnings_list`, `info_button` + `chart_info`;
  3. variants, named by role and not by colour: `surface-main` (gold → coral), `surface-second` (lavender),
     `surface-third` (paper); `class="card surface-third"`.

  Graphic tokens `--color-scale-cold/-warm/-normal/-today` colour the record scale of History; each block sets its
  own, so the scale stays bright and its marks stay apart on any background. The same for the hours curve:
  `--color-chance` (its digits) and `--color-curve` (the line, the dots, the fill); `surface-second` sets darker
  blues, because the paper's are too light on lavender. To restyle the site, edit only
  `design.css` and run the tests (see "Contrast" in [Colours](#colours)). Three parts of the look live elsewhere, on
  purpose: the icon sizes (`ICON_SIZE` in `templates/_icons.html.j2`, a template needs them as numbers), the chart
  font sizes (12 and 14 px in `charts.py`, the same steps as the text scale) and the 8 colours of the warming
  stripes (`STRIPE_COLOURS` in `export_cgo.py`: ColorBrewer RdBu, a data palette that stays the same on any theme).
- **One page frame** (2026-12-05): every page has the same frame, `.page-frame` (used by
  `base.html.j2`): at least `100svh` minus the bottom menu (`--nav-h`, the only place of that height), a flex column
  whose `main` grows. So the footer is at the bottom of the screen on a short page and right after the content on a
  long one. A page gives the free height to one block with `flex-1` and caps it with `max-h-*` (Now: the weather
  card, 7 days: the chart card, Sources: the card). `svh` is the height with the browser bars shown, so nothing
  jumps while the page scrolls. A chart block has `contain-size`: ECharts draws a canvas of whole pixels, so a
  220.5 px block got a 221 px canvas and pushed the 7-days page 1 px past the screen. Measured (Playwright, phone
  emulation, snap Chromium, `scrollHeight`): Now, 7 days and Sources are exactly one screen at 412×839, 412×915,
  390×844 and 1280×1000, and scroll at 360×740 and 360×640 (no free height).
- **One section title** (2026-12-05; inside its block since 2026-12-14, user: "all titles of charts and tables in
  their block, not apart"; before, some stood above the card on the page, some inside, two ways even on 7 days):
  every section title comes from the macro `section_head` (`_macros.html.j2`) and is inside the first block of its
  section, on the line of the block's text, 4 px above its first part. A chart card gets it with the `chart` macro's
  `head` (and a sentence with `lead`, above the chart; the card then starts with its 12 px). A section of several
  blocks has the title in the first one (History "On this day": in the records scale; the sentence goes into the
  chart card). A group of small cards is one card with the title and the parts as rows or cells (user, 2026-12-14):
  Now "Next hours" (the cells fill it with 8 px round them; the day cells are `#24365f`, lighter than the card, which
  has the old day colour; its title is only for a screen reader since 2026-12-14: the hour in each cell says what
  the row is, and the visible title made Now 3 px too high on the iPhone 16 app with the CI sample), History
  How it works "The pipeline" and "The rules of the mean" (rows). No text
  of a section stands on the page outside a block.
- **One table rule** (design canvas round BH, BH4, user 2026-12-08; before, the 7 days list and the Months tables
  looked like two sites): every table or list of rows (7 days "Day by day", Months "Week by week" and "Next 6
  months", How it works) has a visible title, 16 px values (`.data-table` and the 7 days rows), rain and snow
  amounts in `text-cold`, and a row of column heads only where a cell cannot say what it is: Months ("(11)" is the
  normal, "+1.3°" is against usual), not 7 days (its cells say "mm" and "m/s"). A table of words, not values (How it works:
  the sources), keeps the 14 px of the text around it (`data-table text-sm`, user 2026-12-08): at 16 px three of the
  11 names broke into two lines, at 14 px one does. On 7 days both titles are in their
  cards since 2026-12-14: the page is 8 px lower than with the chart title above its card (phone check: iPhone 17
  +35 px, iPhone 16e +65 px, before +43 and +73; the other phones fit).
- **One chart card rule** (design canvas round BK, BK1, user 2026-12-08): the title of a chart (`section_head`, with
  its ⓘ) is inside the card since 2026-12-14 (user; BK1 had put it above the card, never inside); the band of the
  model spread (7 days only, since Months has the strip) is `line_2` at 45 % (`export.py`) and has the key
  "forecast spread" in the legend. The gold summary card of Months is not a chart title: it is
  the page's main block and stays.

#### Scales

The templates use only these values (user, 2026-12-05: "the spacing and the fonts are not standard enough").
`tests/test_design.py` refuses any other spacing step, text size, weight or corner in the templates and in
`build.py`, with a short list of measured exceptions (the trim of the big temperature, the safe area, the 13 px
under a chart's axis labels). Before: 9 spacing steps (2, 4, 6, 8, 10, 12, 14, 16, 20 px), 7 corners, 4 weights and
a `text-[11px]` that the docs had already forbidden, so a rule without a test had drifted. It drifted again when
the test was cut with the design tests on 2026-12-07: the same day brought `text-lg` and `gap-1.5`, so the test is
back since 2026-12-08 (`text-lg` joined the scale, the key of an ⓘ card took `gap-1`). Positions and sizes (`top-*`,
`h-*`, a border width) have no scale: the marks of the History record scale are measured to the pixel.

| Scale | Values | Where |
|---|---|---|
| Spacing steps | 2, 4, 8, 12, 16, 24 px (`0.5`, `1`, `2`, `3`, `4`, `6`) | inside cards and rows |
| `gutter` 16 px | the screen edge to a block | `.page-block`, `.section`, the footer: the only places of the page margin |
| `title` 24 px | the screen edge to a title's text | `page_header`, `section_head` (gutter + 8 px) |
| `stack` 8 px | between the blocks of a page, between the parts of a section, a title to its content | `.page-block`, `.section > * + *`; the hour cells have the same `gap-2` |
| `section` 24 px | between the sections of a long page | `.section` |
| Corners | `card` 16 px, `hero` 28 px, `chip` 6 px, `mark` 3 px, `full` | cards and hour cells; the weather block; tool tags, the today frame; legend keys, the normal band; pills, dots, bars |
| Text sizes | 12 `text-xs`, 14 `text-sm`, 16 `text-base`, 18 `text-lg`, 20 `text-xl`, 96 `text-8xl` px | the charts too: labels 12 px, tooltip 14 px; 18 px only for the History records |

So a page has one small gap (8 px) and one big one (24 px). The gap between blocks was 10 px on Now and 12 px
elsewhere: 12 px everywhere made Now 16 px taller than the Pixel 7a screen (`scripts/screens.py`, 2026-12-05),
because its blocks had no free height left; 8 px fits, and it is the gap of the hour cells too. A spacing role must
not be named after a keyword of a static Tailwind class: Tailwind makes `inline-<role>` (a width) from every
`--spacing-<role>`, so a role named `block` made `inline-block` 8 px wide and squeezed the legend keys (seen on the
shots).

**The font and the weight come from the role of the text**, not from the place (user, 2026-12-05: the "Next 6
months" card had two fonts and three weights with no rule: the range in the header in the number font, the same
dates in the rows in the text font, "as usual" in the number font):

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
  22 px (the icon in the line under the temperature on Now since 2026-12-15, round CL4; before, 80 px above it), `row` 28 px (Next hours, the Tomorrow card since 2026-12-06 (was 40 px), the
  7 days rows and hour cells) and `detail` 20 px (the line icons of the details grid; with their 2 px stroke they
  look about as big as the weather icons). `card` and `row` were 32 and 24 px until the user asked for bigger ones
  (2026-12-05). Controls (nav tabs, chevron, alert, close) and the 12 px icons inside the Tomorrow badges (`.pill`, sized to its 12 px text) keep their own sizes.
- **"Precip. today" has a rain gauge icon** (user, 2026-12-06, design round AB, from 5 variants): a measuring glass
  with marks, filled to its level, because the row shows an amount in mm. It replaced five rain streaks; an umbrella,
  a cloud with rain and a drop with ripples were the other variants (a single drop is Humidity's).
- **One optical height of the weather icons** (user, 2026-12-06, design round Z2): in Next hours the moon (15.7 units
  high in the 24-unit box) looked a size bigger than the cloud (11.6). Measured with `getBBox()` in Chromium, the
  drawings are now: moon 14.1, cloud 13.0 × 19.2 (a wide shape looks bigger than its height, so 1 unit lower), fog
  10, each centred on y = 12. The cloud with rain, snow or thunder is the same cloud (19.2 wide), 3.6 units higher,
  its drops and flakes 0.5 lower. The coordinates were rescaled, not `transform="scale()"`, so the stroke stays 1.5.
- **Weather icons in motion** (user, 2026-12-05, design W7e from 14 variants): our own line icons stay, with CSS
  motion (`styles/design.css` «Weather icons in motion»). Rain and snow fall in every icon; only the big icon on
  Now (`weather_icon(..., hero=true)`, class `wx-hero`) also turns its rays (14 s), floats its cloud (6 s, ±1.5
  units left–right and ±0.7 up–down), rocks its moon, drifts its fog and flashes its lightning, so the rows of small
  icons stay calm. "Reduce motion" stops everything (`!important`: the `.wx-hero …` rules are more specific), so the
  phone check sees the still drawing. Not chosen: the animated Meteocons icons (MIT; fill, line, flat, monochrome).
  Their white clouds and small pale snow were lost on the blue weather card and the paper Tomorrow card, their motion
  was hard to see at 28 px, and their SVGs repeat the same `id`s, so they would need `<img>` files and a second
  colour set for the light cards. The sun behind a cloud now has all 8 rays; a mask (`weather_icon_defs()`, once
  per page in `base.html.j2`) cuts the cloud's shape, 1 unit wider, out of the sun, so a turning ray goes under the
  cloud and comes out again. Before, only the 4 rays outside the cloud were drawn, and a turning sun showed the gap.
  The mask lives in a 0 px `<svg>` (a mask inside `display: none` is not drawn); the hero's mask floats with its
  cloud. Since 2026-12-14 every shape behind a cloud is cut this way: the clouds are lines without a fill, so the
  moon of partly-night showed through its cloud and the top of the lightning crossed the thunder cloud's line (seen
  on a catalog of all 11 icons, every size, 8 frames of the hero's motion). The hero's moon rocks around its lower
  horn, which stays under the cloud: rocked around its middle, the horn came out beside the cloud as a loose dot.
- **No page transition** (user, 2026-12-06, from 4 variants): a click on a nav tab changes the page at once. Not
  chosen: cross-document View Transitions (`@view-transition { navigation: auto; }`) as a fade of 150 ms or 250 ms,
  or a fade with a 24 px slide in the direction of the tab (that one needs a `pagereveal` script in `<head>`). The
  variants were shown side by side, with a ×4 slow motion. Firefox supports cross-document transitions only in part
  (caniuse, 2026-12-05).
- **One style for every chart card** (user, 2026-12-05): inside the card come the title (since 2026-12-14), the
  chart, then everything that explains it: the summary, the legend (HTML, `legend_key` in `_macros.html.j2`
  + the `legend` class, also on 7 days instead of ECharts' own legend at the top; its labels are lowercase on every
  page, user 2026-12-07: "high", "precip. mm", as on History) and the source. All of it is
  centred (user, 2026-12-05, later the same day; it was left-aligned on the 16 px line before).
- **One vertical rhythm in every chart card** (user, 2026-12-05): 16 px, the plot, 8 px (ECharts' `axisLabel.margin`),
  the x-axis labels, 12 px (`.chart-caption` margin; `grid.bottom` is 0 in `charts.py`), the text under the chart,
  16 px to its baseline; a legend right under the chart has no margin of its own, after a summary 8 px. The bottom
  counts to the baseline, as the top counts to the top of the digits (user, 2026-12-05: 16 px to the bottom of the
  line box left 20.6 px under the letters, measured on the pixels): the card has 12 px of padding under text (a 12 px
  line has ~4 px under its baseline) and 13 px under the x-axis labels when there is no text (their box has ~3 px).
  Measured after: 16.0–17.1 px at the top and 16.0–16.4 px at the bottom of every chart (Pixel 7a). Before, the gap from the
  labels to the text was 7, 8 or 14 px, and 0 under the stripes (measured on the live site, Pixel 7a).
  `scripts/screens.py` checks the 12 px too.
- **16 px free on every side of a chart card** (user, 2026-12-05): whatever the chart draws (the plot, the axis
  labels, a mark's label) starts and ends 16 px inside the card on the left and the right, the top y-axis label is
  16 px under the card's top, and the baseline of the centred text under the chart is 16 px above its bottom (see
  above). The card has `px-2 pt-4` (the `chart` macro); `grid.top` is 0 (`charts.py`: containLabel keeps room for the top label), the
  dot chart's 17 px are only the room of its "today" label. Left and right are set after the layout by
  `static/charts.js` (`fitSides`): ECharts' containLabel also keeps room for the x-axis label of the first or last
  category, even when it is hidden, so the right gap was 16–24 px and changed with the data (measured 2026-12-05,
  Pixel 7a: 7 days 19, Months 24, the History trend 18; `alignMaxLabel`, `outerBoundsMode` and `hideOverlap` did not
  change it). `fitSides` measures the drawn edges and moves `grid.left`/`right` by the difference (up to 3 passes;
  it first fixes the automatic label interval, else a narrower plot showed another last date and the passes never
  settled). `scripts/screens.py` checks the four gaps of every drawn chart on 10 phones. `fitSides` needs a chart
  without animation: while ECharts animated the grid change, it measured 8 / 11 px on 7 days and 8 / 4.3 px on the
  History trend, and 25–67 px on the right after a width change (recorded 2026-12-05, Playwright, Pixel 7a). Since
  2026-12-06 no chart has an animation ([Charts](#charts)), so the chart is drawn once and fitted at once.
- **One line for every card** (user, 2026-12-05): the content of every other card starts 16 px inside it (`.card`:
  1rem), so text in cards one under another is on one line. A chart card has 8 px (the `chart` macro, `px-2`, so
  the chart is wider); the y-axis labels start on the same line: `GRID_LEFT = 5`
  in `charts.py` (16 − 8 px of the card − 3 px). `containLabel` puts the widest label at `grid.left` whatever the
  labels are, and its text starts 3 px further (measured 2026-12-05, Playwright, Pixel 7a: y ranges 10..30, 0..8,
  −30..−10, 100..1500 all gave the same edge; `grid.left` 0, 8, 20 gave 3, 11, 23 px; the cause of the 3 px is not
  checked). The History tiles ("7 days −2.2°") were centred with 8 px padding, then left-aligned like every card; since
  2026-12-14 (user) they are centred again (`data-centred`, off the line on purpose).
  `scripts/screens.py` checks the line on every card (the leftmost text, icon, swatch or badge) and on the labels of
  every drawn chart, so the pre-commit hook and CI catch a card off the line. Before: chart text and labels at 35 px
  from the screen edge, every other card at 32 px; and until 2026-12-05 `charts.js` measured the labels after the
  drawing and moved the text, so the legend jumped about 50 ms after the chart appeared.

## Charts

- **Chart info (ⓘ)** (2026-12-07, design canvas round AU, variant AU1): every chart has a small ⓘ after its section
  title. The 7 days chart had none, so it got its own title "Hour by hour" (canvas round AW, AW1), in its card
  (the chart card rule in [Design system](#design-system)). A tap opens a card over the page
  (HTML `popover`, no JavaScript; a tap outside or × closes it) with what the chart shows, how it is made, the
  sources with links and the number of models; no link to How it works (user, 2026-12-07; the footer has it). So the page keeps one sentence per
  section and no caption, and the details are one tap away. Macros `info_button`, `chart_info` and the shared shell
  `popover_card` (also the stale data list) in `_macros.html.j2`; numbers come from the data (`site.forecast_models`
  from `config.toml`, the Months models from `months.json`), provider links from `config.toml` `[providers]`
  (`site.providers`). The button is a 44 px tap area around an 18 px icon; negative margins keep the title line's
  height. The card sits after a colour block, never in it. It opens in the middle of the screen: Tailwind's reset
  sets `margin: 0`, so the card needs `my-auto` for the browser's centring. One test: every `popovertarget` names a
  popover on the same page (a wrong id fails silently). The two tables of Months ("Week by week", "Next 6 months")
  have an ⓘ too since 2026-12-07 (user): what the light normal band means (no key since 2026-12-14), and that SEAS5's "usual"
  is its own model climate; the notes under the tables are gone. The list "Day by day" of 7 days too since
  2026-12-14 (user), with no key (the line is plain enough): the number of models and that the wind is the day's
  mean (what a tap opens: the chevron says it, user 2026-12-14).
- **The text of an ⓘ card: one rule for every card, also the new ones** (user, 2026-12-07: "shorter and clearer,
  with pictures"):
  1. **No key of marks** (user, 2026-12-14; a key of pictures, one mark per line, from 2026-12-07): the legend
     under a chart has the marks, up and down on a bar chart are plain, and a colour that needs words gets them in
     a sentence (Next 6 months: "each month against the usual"; Every year since says only "one stripe per year,
     against the official normal": its blue and red are plain, user 2026-12-14). The macros `info_key` and `info_mark` were removed with the last key.
  2. **At most two short sentences**, only for what the block does not say itself: how it is made (the number of
     models, the station), a limit ("the last days have fewer"). Numbers come from the data, never typed.
  3. Last: **"Data: …"** with the provider links. The long story is on How it works (the footer links it).
  No sentence repeats the section title or the sentence on the page; plain words, no "least squares".
- **Contract:** `src/mriaka/charts.py` builds ECharts options as Python dicts (`base_option`, `write_chart` →
  `site/data/charts/<name>.json`). The JSON has no JavaScript functions, and the X axis uses categories with labels
  made in Python, so the browser never computes time zones.
- **The options are embedded in the page** as `<script type="application/json" id="chart-<name>">` (Jinja `tojson`:
  `<` becomes `<`). Why: as a separate JSON file, the service worker fetched it network-first, so every visit
  waited for one more round trip. Measured on a repeat visit (CPU ×4, 1.6 Mbit/s, median of 5): RTT 150 ms: 7 days
  529 → 420 ms, Months 493 → 387, History 512 → 402; RTT 600 ms: 1457 → 866, 1408 → 837, 1387 → 828.
- **Custom ECharts 6.1.0 build** (`scripts/build_echarts.sh` + `scripts/echarts_entry.js`): it downloads the npm
  tarballs with `curl`, checks `dist.integrity` (sha512) and bundles with esbuild: no npm. Only Line, Bar, Grid,
  Tooltip, DataZoomInside, MarkLine, MarkArea, Legend and the Canvas renderer; it exports only `init`. 198 KB gzip
  against 240 KB for `echarts.common.min.js` (−17 %). The file is committed in `static/vendor/` with its LICENSE and
  NOTICE (Apache-2.0 §4; d3 and zrender parts: BSD-3). A new chart type = a new part in `echarts_entry.js` + a
  rebuild. The build has no `title` and no `visualMap`.
- **Loading:** `static/charts.js` loads ECharts once, when the first chart comes within 200 px of the screen. 7 days,
  Months and History preload it (`<link rel=preload>`), so the download starts with the HTML. The service worker
  saves it at install, with the pages (`PRECACHE_STATIC` in `build.py`, since 2026-12-06): a tap from Now to a chart
  page takes it from the cache. The cost: every visitor whose browser installs the worker downloads ~200 KB more,
  after the first page has loaded. With the preload, the 7 days chart was ready in 2.14 s instead of 3.04 s on the
  first visit and 0.81 s instead of 1.39 s on a repeat visit (CPU ×4, RTT 150 ms, 1.6 Mbit/s, 2026-12-04).
- **No start animation** (user, 2026-12-06; `"animation": false` in `base_option`): a chart is complete in its first
  frame. It was 1000 ms (the default), then 300 ms, then 200 ms. For the animation `charts.js` drew each chart twice
  (once without animation to fit the sides, then `clear()` and once more with it); now it draws once. Charts that come
  into view together are drawn one per frame, so the first one shows before the next is drawn.
  Measured with the precache and the History preload (local server, Playwright, Pixel 7a, CPU ×4, median of 3; ms from
  the navigation start to the first chart canvas, before → after): first visit 7 days 1283 → 567, Months 1092 → 552,
  History 855 → 546; a tap from Now 1228 → 369, 562 → 345, 846 → 334; a repeat visit 890 → 392, 356 → 312,
  676 → 279.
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
- **Cache version = a hash of the code** (`code_version` in `build.py`: `static/`, `templates/`, `styles/` and
  `build.py`), not the build time: a deploy does not make the phone download ECharts again. Precache: the pages in
  `PAGES` and the files in `PRECACHE_STATIC` (`build.py`), so the whole site opens offline after one visit; ECharts
  is cached at runtime, once a chart was drawn. The precache asks the network with `cache: "reload"` (2026-12-05): a
  plain `cache.addAll` takes a file from the browser's HTTP cache (`max-age=600`), so an old file could enter the new
  cache and stay there, cache first, until the next change of the code.
- **Network first waits 4 s**, then shows the cache (slow mobile internet); a late answer still updates the cache.
- **Fast start from the home screen.** A saved page is still current until the first run (:17, :37 or :57 UTC)
  after its `Last-Modified` (GitHub Pages gives the deploy time; a run takes 60–91 s). Then the service worker shows
  it at once and updates the cache in the background; otherwise it is network first as before. No safety margin is
  needed: between the run's start and the end of the deploy the network still serves the old page with the old
  `Last-Modified`. A manual data run between two runs shows one visit later. A code deploy does not (2026-12-07):
  it changes the cache name, the new worker precaches the new pages and takes over the open page, and `pwa.js`
  reloads it once on `controllerchange` (not on the first visit, when there was no worker before; before this the
  first open after a deploy showed the old page). `RUN_MINUTE_UTC = 17` and
  `RUN_EVERY_MINUTES = 20` in `build.py`; a test compares them with the Worker's cron. Navigation preload is used
  where available (`self.registration.navigationPreload`); pages are fetched with
  `{cache: "no-cache", redirect: "manual"}` (a navigation `Request` cannot be passed with options: TypeError); a
  preload answer whose `Date` is before the last run is fetched again (GitHub Pages sends `max-age=600`). Measured
  (snap Chromium, CPU ×4, the service worker stopped before each open, like a start from the icon; FCP of Now,
  median of 5): a current copy: RTT 600 ms 744 → 140 ms, RTT 3000 ms 3124 → 124 ms. On a phone with Firefox Android
  the start from the icon did not feel faster; the cause is not checked.
- **`ignoreVary`** in cache lookups: GitHub Pages answers `vary: Accept-Encoding`.
- **The dbt docs (`/docs/`) are not cached:** it is one big page (2.9 MB, 0.63 MB gzip), too much for a phone cache.
- Project page `…github.io/mriaka/`: all paths are relative; `sw.js` is at the site root (scope `/mriaka/`); the
  manifest is in `static/` (`id` / `scope` = `../`).
- **Icons:** the PNG icons are rendered from `icons/icon-lavra.svg` by `scripts/render_icons.sh` (Chromium) and
  committed; CI does not render them. The tab icon is `static/favicon-lavra.svg` (drawn for 16–32 px); the app icon
  is only in the manifest. **A new design gets new file names** (2026-12-05): a phone kept the old icon from the same
  URLs although the site served the new files (checked by sha256).
- **`start_url` = `../index.html`** (2026-12-05): Firefox Android names a home-screen web app shortcut by its
  `start_url` (`WebAppShortcutManager`), so after the redesign the old shortcut showed the plain Firefox icon; a new
  `start_url` gives a new shortcut, and on the phone it showed the new icon. Firefox makes a web app shortcut only
  for an icon of 192 px or more.
- **`start_url` = `../index.html?icon=lavra`** (2026-12-06): the redesign of 2026-12-05 (the tower on the ground)
  got new file names but kept the `start_url`, and the phone again added the old icon to the home screen, while the
  browser tab showed the new one. So the `start_url` now names the icon design, and a test keeps it equal to the
  icon file names: a new design gets a new shortcut. `sw.js` saves a page without its query, so this `start_url`
  uses the precached `index.html` offline. The old shortcut keeps its old icon: remove it, then add the app again.
  Confirmed on the phone the same day (v0.14.1): the new shortcut has the new icon.
- **The icon design** (user, 2026-12-05, from 25 drawn variants): Kyiv in drizzle: a low cloud over the Dnipro and
  the Great Lavra Bell Tower on a light blue sky; the favicon is the same scene simplified. The light sky stands out
  on a dark phone wallpaper (the first icon, on `#101418`, blended with a `#202124` wallpaper). Everything that
  matters is inside the maskable circle (radius 205 of 512).
- **The bell tower stands on the ground** (2026-12-05, from 15 more variants): in the first version its base ended at
  y=308 while the hill under its left edge was at about y=322, so on the phone the tower floated over the bank. Now
  the tower is drawn before the right bank and its lowest tier goes down into the hill: the bank covers its foot
  whatever the slope. The tower also moved a little right (x=408), and the cloud a little left and smaller; the cross
  is near the edge of the maskable circle, so the tower cannot move further right without getting smaller.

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
  owner's laptop (a 1920×1080 window, zoomed as above; it counts as a main device) and prints
  one line per page and phone: `fits` or how many px the page scrolls, content past the right edge of the screen,
  text cut by `overflow: hidden` or an ellipsis, console errors and failed requests (exit code 1 on an overflow or an
  error, or when Now, 7 days or Sources do not fit the main phone or leave an empty band above the footer on any
  size), then saves one screenshot sheet per page;
  `--url` checks the live site.
  - The phones are Playwright device presets, popular models from 2023 on: Pixel 7a (also as an installed app,
    412×915), iPhone 16 as an installed app (below), Galaxy S24, Galaxy A55, Pixel 9 Pro XL, Pixel 10, iPhone 17 Pro Max, iPhone 16 Plus, iPhone 17,
    iPhone 16e (360–480 px wide). A preset's viewport is the part the browser shows: on an iPhone it is 651–763 px
    high, not the 844–956 px of the screen, because Safari's bars take the rest. Phone emulation is needed: a plain
    `chromium --headless --window-size=360,...` lays the page out 500 px wide and only crops the picture.
  - **The main phone is the owner's Pixel 7a** (user, 2026-12-05): the design is made for it, so the one-screen
    pages must fit it (412×839 in Chrome and 412×915 as an app); on the other phones they may scroll, but nothing
    may pass the right edge. Measured 2026-12-05: 7 days and Sources fit the Pixel 7a; 7 days scrolls on Galaxy S24,
    Pixel 10 and every iPhone (+27 to +156 px).
  - **Now must also fit an iPhone 16 as an installed app** (user, 2026-12-10: on an iPhone 15/16 app, Now scrolled
    by 25 px, the footer under the menu). The `iPhone 16 app` row is checked with the main phone (`MUST_FIT`, also in
    CI and the hook), only for Now: 7 days still scrolls there (+26 px). Its size: the screen is 393×852, the status
    bar takes 59 px, so the web view is 793 px high (an iPhone 16 Pro app reports `innerHeight` 812 of a 874 px
    screen, [WebKit bug 301994](https://bugs.webkit.org/show_bug.cgi?id=301994); not measured on a device), with the
    34 px home bar at its bottom. Chromium has no safe area (`env()` is 0), so the row sets design.css
    `--safe-bottom` to 34 px instead. Two things make Now fit it (canvas BW1, 2026-12-10), both only on a screen
    lower than 52rem (832 px, the `short:` variant of design.css; the Pixel 7a in Chrome is 839): the page header in
    one line ("Kyiv  Mon 7 Dec", −20 px) and the detail rows of Now 4 px lower (−12 px). And on every phone with a
    home bar, the menu keeps the bar's top 16 px under its tabs (`--nav-under`: the labels end 14 px above the
    bar's line, −16 px); a phone without one is not changed.
  - **CI runs it** (2026-12-05) on the sample's pages, only on the main phone, by day and at night: a red CI blocks
    the merge into `main` ([architecture.md](architecture.md#ci)). `--clock` fixes the page's clock, because
    `static/now.js` moves Now to the time it is opened (the sun or the moon on the arc, the stars, the order of the lines). The
    sample is one data state; live data can still add a line (a warning, a longer rain text).
  - **And before each commit** (user, 2026-12-05: not only after the push): the git hook `scripts/pre-commit`
    (install once: `ln -sf ../../scripts/pre-commit .git/hooks/pre-commit`) runs the same check, on the same
    sample and clocks as CI, on the staged files, when the commit changes an input of the site
    ([architecture.md](architecture.md#ci)). Until 2026-12-14 it built from the working tree and the local
    `site/data`: a commit that made Now 3 px too high for the iPhone 16 app on the sample passed it on local data,
    and CI went red later ("Every section title inside its block"; the new hook stops that commit).
    A failed check stops the commit (tested: a 40 px bigger gap on Now gave "+129 px TOO HIGH", no commit).
  - The script needs no fixed waits: it turns motion off (`prefers-reduced-motion`, so the charts draw without
    animation) and waits for the fonts and a drawn chart.
  - **Speed** (user, 2026-12-05: the hook took about 11 s, goal under 5 s): 2.6–3.2 s now, build included.
    Measured: one check in a new browser context cost about 0.33 s, a navigation in a warm context (fonts and CSS
    in its cache) 0.03–0.1 s, and checks in parallel barely helped (12 checks: 4.0 s one by one, 2.2 s four at a
    time, 2.4 s sixteen at a time). So the script opens one context per phone and clock and visits the pages in it
    one by one; `--clock` can be given several times (one process, one browser start for day and night); only Now
    reads the clock (`static/now.js`), so only Now is checked at each clock, the other pages once without one (a
    fixed clock made a page 2–3 times slower); `--build` builds the pages and the CSS (~1.1 s) while the browser
    starts (~1.1 s). Blocking the service worker changed nothing (tested).
- **Phone screenshots** in the README come from a local build on fresh data: snap Chromium at 390×844, scale 2, only
  the first screen, WebP quality 82 (251 KB instead of 632 KB of PNG).

### Lighthouse with snap Chromium

`chrome-launcher` cannot start the snap Chromium by itself ("waiting for dynamic debugging port"). What works: start
Chromium with `--remote-debugging-port=9333` and a `--user-data-dir` under `~/snap/chromium/common/`, then run
`npx lighthouse@12 <url> --port=9333`.

To measure on a slow network: the Chromium network emulation does not slow down requests from the service worker,
and on `127.0.0.1` it does not slow down anything. Serve the site on the machine's network address with gzip, or add
the delay in the local server.
