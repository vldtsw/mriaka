# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright==1.65.3", "pillow>=12"]
# ///
"""Check the built site (site/) on 11 phones and a laptop: a text report for every page and phone, and one picture per page.

    uv run scripts/screens.py [page ...] [--sizes all|main|android|iphone|desktop] [--no-shots] [--full] [--build] [--url URL]
                              [--clock 2026-12-04T12:00+02:00 --clock 2026-12-04T22:00+02:00]

The main phone is the owner's Pixel 7a (in Chrome and as an installed app, rows marked `*`): the design is made for
it. The one-screen pages (Now, Sources) must fit its screen; on the other phones they may scroll, but
nothing may pass the right edge. Now must also fit an iPhone 16 as an installed app (`MUST_FIT`, checked with the
main phone). A screen bigger than the Pixel 7a (the owner's laptop, a 1920×1080 window, also
marked `*`; a tall phone) shows its layout zoomed (templates/base.html.j2), so a one-screen page must fill it like the
phone: no empty band above the footer, on every size. Every measure below is in the page's own pixels (screen
pixels / zoom).

The phones are Playwright device presets (user agent, touch, the viewport the browser really shows, without its
bars), always on Chromium. The report says, for each page and phone:
- `fits` or `+N px`: how much the page is higher than the screen (it scrolls by N px);
- overflow: content that passes the right edge of the screen (a sideways scroll, a cut card), with the elements;
- clipped: text cut by `overflow: hidden` or an ellipsis;
- empty band: on a one-screen page, more free height between the last block and the footer
  than the footer's own margin (a block that cannot grow any more, user 2026-12-05);
- off the 16 px line: the content of a card does not start 16 px inside it, where every text of a card starts; a
  chart card instead needs 16 px free on all four sides: from the drawn chart (plot and axis labels) to the left
  and right edge, above it, and below the baseline of the centred text under it (12 px to its line box; 13 px to
  the box of the x-axis labels when there is no text), and 12 px
  from the x-axis labels to that text (static/charts.js, design.css .chart-caption, the `chart` macro);
- errors: console errors, page errors and failed requests.
Once per run, when Now is checked: static/now.js against build.py. Opened at the moment the page was built for
(`#sun[data-at]`), the script must leave the sun card and the weather block as the build made them (their text and
their classes, e.g. day or night): it copies the rules of build.sun_state, moon_state, sky_lines, sky_details and
sky_state, and a change made in one of them only would show here.
The exit code is 1 when there is an overflow, a text off the line, an error, a now.js that disagrees with the build,
or a one-screen page that does not fit the main phone. Pictures: one sheet per page (Android row, iPhone row),
also at half size, in ~/snap/chromium/common/mriaka-shot/out/ (the snap Chromium can write only under ~/snap).

The site is served over HTTP (as on GitHub Pages: the service worker and the requests work as live). Charts are
drawn without animation (`prefers-reduced-motion`, see static/charts.js), so the script waits for a drawn chart,
never for a fixed time. Run `--build` (or `python -m mriaka.build` and `scripts/tailwind.sh`) after a template change.

`--clock` fixes the page's clock: static/now.js moves Now to the time the page is opened, and at night the sun card
has one more line (the moon), so a check without it depends on the hour it runs. Give it several times (CI and the
pre-commit hook: by day and at night): Now is checked at each clock, the other pages, which do not read the clock,
once. Each phone and clock gets one browser context, and its pages are opened in it one after another (fast: the
fonts and CSS are in its cache). `--build` builds the pages and the CSS while the browser starts.
The browser is the snap Chromium when it is there (the laptop), else Playwright's own (`playwright install chromium`,
GitHub Actions).
"""

from __future__ import annotations

import argparse
import asyncio
import functools
import http.server
import os
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw
from playwright.async_api import Browser, Playwright, async_playwright

ROOT = Path(__file__).resolve().parents[1]
SITE = Path(os.environ.get("MRIAKA_SITE", ROOT / "site"))
WORK = Path.home() / "snap/chromium/common/mriaka-shot"
SNAP_CHROMIUM = "/snap/bin/chromium"
# None: Playwright's own Chromium (in CI, where there is no snap).
CHROMIUM = os.environ.get("MRIAKA_CHROMIUM") or (SNAP_CHROMIUM if Path(SNAP_CHROMIUM).exists() else None)
PAGES = ["index", "months", "history"]
PARALLEL = 8
# The pages that read the browser clock (static/now.js): only they are checked at each --clock, the other pages
# once without one (a fixed clock makes a page 2-3 times slower to check).
CLOCK_PAGES = {"index"}
ONE_SCREEN = {"index", "sources"}  # must fit the main phone's screen (docs/frontend.md)
MAIN = {"Pixel 7a", "Pixel 7a app", "Laptop"}  # the owner's phone (the design is made for it) and laptop
# A phone that is not the owner's, but where these pages must fit too (checked with the main phone, `--sizes main`):
# a common iPhone as an installed app, where Now scrolled by 25 px (user, 2026-12-10).
MUST_FIT = {"iPhone 16 app": {"index"}}

# (row, label, Playwright preset, viewport override). The main phone comes first.
PHONES = [
    ("android", "Pixel 7a", "Pixel 7a", None),
    ("android", "Pixel 7a app", "Pixel 7a", {"height": 915}),  # installed as an app: no address bar, the whole screen
    ("android", "Galaxy S24", "Galaxy S24", None),
    ("android", "Galaxy A55", "Galaxy A55", None),
    ("android", "Pixel 9 Pro XL", "Pixel 9 Pro XL", None),
    ("android", "Pixel 10", "Pixel 10", None),
    # Installed as an app: 852 px minus the 59 px status bar = 793 px (the web view, WebKit bug 301994), with the
    # 34 px home bar at its bottom. Chromium has no safe area, so `home_bar` sets design.css --safe-bottom instead.
    ("iphone", "iPhone 16 app", "iPhone 16", {"height": 793, "home_bar": 34}),
    ("iphone", "iPhone 17 Pro Max", "iPhone 17 Pro Max", None),
    ("iphone", "iPhone 16 Plus", "iPhone 16 Plus", None),
    ("iphone", "iPhone 17", "iPhone 17", None),
    ("iphone", "iPhone 16e", "iPhone 16e", None),
    ("desktop", "Laptop", "Desktop Chrome", {"width": 1920, "height": 1080}),  # the owner's laptop, a browser window
]

# The phone's home bar (an iPhone): design.css reads it from --safe-bottom, set on <html> as soon as it exists.
HOME_BAR_JS = """
new MutationObserver((_, watch) => {
  if (!document.documentElement) return;
  document.documentElement.style.setProperty("--safe-bottom", "%dpx");
  watch.disconnect();
}).observe(document, { childList: true });
"""

# Runs before the page's scripts: keeps every chart that charts.js makes, so MEASURE_JS can find where ECharts drew
# the y-axis labels (they are on a canvas, not in the DOM).
CAPTURE_JS = """
Object.defineProperty(window, "echarts", {
  configurable: true,
  get() { return this.__echarts; },
  set(lib) { this.__echarts = { ...lib, init: (...a) => { const c = lib.init(...a); (window.__charts ??= []).push(c); return c; } }; },
});
"""

# Runs in the page after load: waits for fonts and the charts near the screen, then measures.
MEASURE_JS = """
async ({ full, width }) => {
  // Not innerWidth: a phone zooms out a page that is too wide, and innerWidth then grows with it.
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const frames = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  const drawn = (b) => b.querySelector("canvas") || b.textContent.trim();
  const waitCharts = async (blocks) => {
    for (const t0 = performance.now(); blocks.some((b) => !drawn(b)) && performance.now() - t0 < 8000; ) await sleep(50);
  };
  await document.fonts.ready;
  const blocks = [...document.querySelectorAll("[data-chart]")];
  if (full) {  // charts.js draws a chart only near the screen: bring each one there
    for (const b of blocks) { b.scrollIntoView({ block: "center" }); await waitCharts([b]); }
    scrollTo(0, 0);
  } else {
    await waitCharts(blocks.filter((b) => b.getBoundingClientRect().top < innerHeight + 200));
  }
  await frames();
  // A wide window zooms the page (design.css `html { zoom }`): the rectangles are in screen pixels, every rule below
  // in the page's own pixels.
  const z = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;

  const name = (e) => {
    const cls = [...e.classList].slice(0, 2).map((c) => "." + c).join("");
    const text = (e.textContent || "").trim().replace(/\\s+/g, " ").slice(0, 24);
    return `${e.tagName.toLowerCase()}${cls}${text ? ` "${text}"` : ""}`;
  };
  const clipsX = (e) => getComputedStyle(e).overflowX !== "visible";
  const insideClip = (e) => { for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) if (clipsX(p)) return true; return false; };
  const all = [...document.body.querySelectorAll("*")].filter((e) => e.getClientRects().length);
  const overflow = all.filter((e) => e.getBoundingClientRect().right > width + 0.5 && !insideClip(e));
  // Report the outermost elements only: their children overflow with them.
  const outer = overflow.filter((e) => !overflow.includes(e.parentElement)).map(name);
  const clipped = all.filter((e) => {
    const s = getComputedStyle(e);
    if (e.clientWidth <= 1 || e.closest("[data-chart]")) return false;  // .sr-only, chart canvases
    const cut = s.overflowX === "hidden" || s.overflowX === "clip" || s.textOverflow === "ellipsis";
    return cut && e.scrollWidth > e.clientWidth + 1 && e.textContent.trim();
  }).map(name);
  // One rule for every card: its content starts 16 px inside it. The leftmost text or icon counts (not a chart's
  // canvas, which is wider on purpose, and not an absolutely placed layer such as the night stars); in a chart card
  // the y-axis labels must start on the same line.
  const LINE = 16;
  const CAPTION_GAP = 12;
  // Under the text of a chart card: 12 px to the bottom of its line box = 16 px to its baseline (the 12 px text has
  // about 4 px of its 16 px line under the baseline; the `chart` macro).
  const TEXT_BOTTOM = 12;
  // Under the x-axis labels of a chart card without text: 13 px to their box = 16 px to their baseline.
  const LABELS_BOTTOM = 13;
  const placed = (e) => { for (let p = e; p; p = p.parentElement) if (/absolute|fixed/.test(getComputedStyle(p).position)) return true; return false; };
  const contentLeft = (card) => {
    let left = Infinity;
    const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
    for (let t = walker.nextNode(); t; t = walker.nextNode()) {
      const host = t.parentElement;
      if (!t.textContent.trim() || host.closest("[data-chart], .sr-only, script") || placed(host)) continue;
      const r = document.createRange();
      r.selectNodeContents(t);
      for (const q of r.getClientRects()) if (q.width) left = Math.min(left, q.left);
    }
    // Drawn shapes: an svg icon, or an element with a background or a border (a legend swatch, a number badge).
    const drawn = (e) => {
      const s = getComputedStyle(e);
      return s.backgroundColor !== "rgba(0, 0, 0, 0)" || ["Top", "Right", "Bottom", "Left"].some((k) => parseFloat(s[`border${k}Width`]) > 0);
    };
    for (const e of card.querySelectorAll("*")) {
      const shape = e.tagName === "svg" ? !e.parentElement.closest("svg") : !e.closest("svg") && drawn(e);
      if (!shape || e.closest("[data-chart], .sr-only, script") || placed(e) || !e.getClientRects().length) continue;
      left = Math.min(left, e.getBoundingClientRect().left);
    }
    return Number.isFinite(left) ? left : undefined;
  };
  // A chart card: the free space on each side, in px. The drawn chart is its plot area and every text ECharts
  // draws (axis labels, a mark's label); below it, the text under the chart (centred, so not on the 16 px line).
  const chartGaps = (card, chart) => {
    const plot = chart.getModel().getComponent("grid", 0)?.coordinateSystem?.getRect();
    if (!plot) return undefined;
    const dom = chart.getDom().getBoundingClientRect();  // screen pixels; the chart's own sizes are page pixels
    let [l, r, t, b] = [plot.x, plot.x + plot.width, plot.y, plot.y + plot.height];
    for (const el of chart.getZr().storage.getDisplayList()) {
      if (!el.style?.text || el.ignore || el.invisible) continue;
      const box = el.getBoundingRect().clone();
      if (el.transform) box.applyTransform(el.transform);
      [l, r, t, b] = [Math.min(l, box.x), Math.max(r, box.x + box.width), Math.min(t, box.y), Math.max(b, box.y + box.height)];
    }
    // The bottom of the text under the chart is the bottom of its last line box (its line-height), not of the
    // glyphs: the glyph box depends on how the platform rounds the font's metrics (CI on Linux gave 17 px where a
    // local Chromium gave 16).
    const caption = card.querySelector("figcaption")?.getBoundingClientRect();
    const bottom = caption ? caption.bottom : dom.top + b * z;
    const c = card.getBoundingClientRect();
    const gaps = { left: (dom.left - c.left) / z + l, right: (c.right - dom.left) / z - r, top: (dom.top - c.top) / z + t, bottom: (c.bottom - bottom) / z };
    // Between the lowest text ECharts draws (the x-axis labels) and the text under the chart: CAPTION_GAP on every
    // chart (design.css .chart-caption).
    if (caption) gaps.caption = (caption.top - dom.top) / z - b;
    // A chart with its title or a sentence in the card (macro chart: head, lead): the text, not the chart, is at
    // the top, as in every card.
    if (card.querySelector(".section-head, .chart-lead")) delete gaps.top;
    return gaps;
  };
  const offLine = [];
  // data-centred: a card whose content is centred on purpose (How it works, the four numbers), so not on the line.
  for (const card of document.querySelectorAll("main .card:not([data-centred]), main figure")) {
    // A card with two charts (History: the stripes of temperature and rain): the last one ends the card, and it
    // counts only once it is drawn itself (the first one alone would put the bottom of the card far off).
    const last = [...card.querySelectorAll("[data-chart]")].at(-1);
    const label = last?.dataset.chart ?? name(card);
    const edge = card.getBoundingClientRect().left;
    const chart = (window.__charts || []).find((c) => c.getDom() === last);
    // A chart card whose chart is not drawn yet (far below the screen, without --full) has nothing to check.
    const gaps = chart ? chartGaps(card, chart) ?? {} : card.querySelector("[data-chart]") ? {} : { left: (contentLeft(card) - edge) / z };
    for (const [side, gap] of Object.entries(gaps)) {
      const want = side === "caption" ? CAPTION_GAP : side !== "bottom" ? LINE : "caption" in gaps ? TEXT_BOTTOM : LABELS_BOTTOM;
      if (Number.isFinite(gap) && Math.abs(gap - want) > 0.5) offLine.push(`${label} ${side} ${Math.round(gap)} px`);
    }
  }
  // The free height above the footer beyond its own margin: 0 when a block of the page took the free height.
  const main = document.querySelector("main"), footer = document.querySelector("footer");
  const sections = main ? [...main.children].filter((e) => e.getClientRects().length) : [];
  const band = sections.length && footer
    ? (footer.getBoundingClientRect().top - sections.at(-1).getBoundingClientRect().bottom) / z - parseFloat(getComputedStyle(footer).marginTop)
    : 0;
  const html = document.documentElement;
  return { height: html.scrollHeight, screen: innerHeight, band: Math.round(band), wide: html.scrollWidth > width, zoomed: innerWidth > width, overflow: outer, clipped, offLine };
}
"""


@dataclass
class Result:
    page: str
    phone: str
    size: str
    clock: str = ""  # the page's fixed clock (HH:MM), when --clock is given
    extra: int = 0  # px the page is higher than the screen
    band: int = 0  # px of empty band above the footer, beyond its margin
    overflow: list[str] = field(default_factory=list)
    clipped: list[str] = field(default_factory=list)
    off_line: list[str] = field(default_factory=list)  # chart texts not on the 16 px line of the card
    errors: list[str] = field(default_factory=list)
    shot: Path | None = None


def serve(site: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    """The built site on a free local port, in a background thread."""
    handler = functools.partial(QuietHandler, directory=str(site))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: object) -> None:
        pass


async def check_phone(
    browser: Browser, pw: Playwright, base: str, phone: tuple, clock, pages: list[str], args, gate
) -> list[Result]:
    """The pages on one phone at one clock: one browser context, the pages one after another in one tab (a new
    context per page cost ~0.3 s; a navigation in a warm one, with the fonts and CSS in its cache, ~0.05 s)."""
    _, label, preset, view = phone
    view = dict(view or {})
    home_bar = view.pop("home_bar", 0)
    device = {k: v for k, v in pw.devices[preset].items() if k not in ("default_browser_type", "device_scale_factor")}
    device["viewport"] = {**device["viewport"], **view}
    width = device["viewport"]["width"]
    size = f"{width}x{device['viewport']['height']}"
    at = clock.strftime("%H:%M") if clock else ""
    results = []
    async with gate:
        context = await browser.new_context(**device, device_scale_factor=1, reduced_motion="reduce")
        try:
            page = await context.new_page()
            current: list[Result] = []  # the result of the page being checked: the listeners write to it
            page.on("console", lambda m: m.type == "error" and current[-1].errors.append(f"console: {m.text[:120]}"))
            page.on("pageerror", lambda e: current[-1].errors.append(f"page error: {str(e)[:120]}"))
            page.on("requestfailed", lambda r: current[-1].errors.append(f"request failed: {r.url.removeprefix(base)}"))
            await page.add_init_script(CAPTURE_JS)
            if home_bar:
                await page.add_init_script(HOME_BAR_JS % home_bar)
            if clock:
                await page.clock.set_fixed_time(clock)
            for page_name in pages:
                result = Result(page_name, label, size, at)
                current.append(result)
                await page.goto(f"{base}/{page_name}.html", wait_until="load")
                m = await page.evaluate(MEASURE_JS, {"full": args.full, "width": width})
                result.extra = m["height"] - m["screen"]
                result.band = m["band"]
                wide = m["wide"] or m["zoomed"]
                result.overflow = m["overflow"] or (["the page is wider than the screen"] if wide else [])
                result.clipped = m["clipped"]
                result.off_line = m["offLine"]
                if not args.no_shots:
                    suffix = f"-{at.replace(':', '')}" if at else ""
                    result.shot = WORK / "out" / f"{page_name}-{label.replace(' ', '_')}{suffix}.png"
                    await page.screenshot(path=str(result.shot), full_page=args.full)
                results.append(result)
        finally:
            await context.close()
    return results


# What now.js may change on Now: the sun card's text and classes, the weather block's classes (day or night).
PARITY_JS = """() => {
  const sun = document.getElementById("sun"), hero = document.querySelector("[data-hero]");
  const text = (el) => el ? el.textContent.replace(/\\s+/g, " ").trim() : "";
  // Classes as a sorted set (now.js removes and adds them again), without sky-instant: now.js removes it on purpose
  // after the first paint (design.css .sky-instant).
  const classes = (el) => el ? [...el.classList].filter((c) => c !== "sky-instant").sort().join(" ") : "";
  return { at: sun ? sun.dataset.at : "", card: text(sun), cardClass: classes(sun), heroClass: classes(hero) };
}"""


async def now_js_parity(browser: Browser, base: str) -> list[str]:
    """Now without JavaScript (the build's state) and with now.js at the build's own moment: the differences."""
    states = []
    for script in (False, True):
        context = await browser.new_context(java_script_enabled=script, reduced_motion="reduce")
        try:
            page = await context.new_page()
            if script:
                await page.clock.set_fixed_time(datetime.fromisoformat(states[0]["at"]))
            await page.goto(f"{base}/index.html", wait_until="load")
            states.append(await page.evaluate(PARITY_JS))
        finally:
            await context.close()
    built, moved = states
    if not built["at"]:
        return ["now.js: the page has no #sun[data-at]"]
    problems = []
    for key, what in (
        ("card", "the sun card's text"),
        ("cardClass", "the sun card's classes"),
        ("heroClass", "the weather block's classes"),
    ):
        if built[key] != moved[key]:
            i = next(
                (n for n, (a, b) in enumerate(zip(built[key], moved[key])) if a != b),
                min(len(built[key]), len(moved[key])),
            )
            problems.append(
                f"now.js changes {what} at the build's moment: "
                f"build «{built[key][max(0, i - 30) : i + 40]}» vs now.js «{moved[key][max(0, i - 30) : i + 40]}»"
            )
    return problems


def sheet(page_name: str, results: list[Result]) -> Path:
    """The shots of one page side by side, one row per phone family, a label above each shot."""
    label_h, gap = 24, 20
    rows: dict[str, list[tuple[Image.Image, str]]] = {}
    for row, label, *_ in PHONES:
        for r in results:
            if r.phone == label and r.shot:
                rows.setdefault(row, []).append((Image.open(r.shot), f"{r.size} {label}"))
    width = max(sum(i.width for i, _ in row) + gap * (len(row) - 1) for row in rows.values())
    height = sum(label_h + max(i.height for i, _ in row) for row in rows.values()) + gap * (len(rows) - 1)
    out = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(out)
    y = 0
    for row in rows.values():
        x = 0
        for image, text in row:
            draw.text((x + 4, y + 4), text, fill="black", font_size=16)
            out.paste(image, (x, y + label_h))
            x += image.width + gap
        y += label_h + max(i.height for i, _ in row) + gap
    path = WORK / "out" / f"{page_name}-sizes.png"
    out.save(path)
    out.resize((width // 2, height // 2), Image.Resampling.LANCZOS).save(path.with_name(f"{page_name}-sizes-small.png"))
    return path


def report(results: list[Result]) -> bool:
    """Print one line per page and phone; True when nothing is wrong."""
    ok = True
    page_w = max(len(r.page) for r in results)
    phone_w = max(len(f"{r.phone} {r.size} {r.clock}".rstrip()) for r in results)
    for r in results:
        height = "fits" if r.extra <= 0 else f"+{r.extra} px"
        too_high = r.extra > 0 and r.page in (ONE_SCREEN if r.phone in MAIN else MUST_FIT.get(r.phone, set()))
        band = r.page in ONE_SCREEN and r.band > 1
        problems = ["TOO HIGH for this phone"] if too_high else []
        problems += [f"EMPTY BAND {r.band} px above the footer"] if band else []
        problems += [f"OVERFLOW {', '.join(r.overflow[:3])}"] if r.overflow else []
        problems += [f"clipped {', '.join(r.clipped[:3])}"] if r.clipped else []
        problems += [f"OFF THE 16 PX LINE {', '.join(r.off_line[:3])}"] if r.off_line else []
        problems += [f"ERRORS {'; '.join(r.errors[:3])}"] if r.errors else []
        ok &= not (too_high or band or r.overflow or r.off_line or r.errors)
        mark = "*" if r.phone in MAIN else " "
        phone = f"{r.phone} {r.size} {r.clock}".rstrip()
        print(f"{r.page:<{page_w}} {mark} {phone:<{phone_w}}  {height:>8}  {' | '.join(problems)}".rstrip())
    return ok


async def build() -> None:
    """The pages (mriaka.build), the CSS (Tailwind) and the measured numbers of How it works (mriaka.build --measure)
    from the working tree, quietly unless something fails."""
    build = ["uv", "run", "--project", str(ROOT), "python", "-m", "mriaka.build"]
    for command in (build, ["scripts/tailwind.sh"], [*build, "--measure"]):
        process = await asyncio.create_subprocess_exec(
            *command, cwd=ROOT, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
        output, _ = await process.communicate()
        if process.returncode:
            sys.stdout.write(output.decode())
            raise SystemExit(f"{' '.join(command)} failed")


async def run(args) -> int:
    if args.sizes == "main":
        phones = [p for p in PHONES if p[1] in MAIN or p[1] in MUST_FIT]
    else:
        phones = [p for p in PHONES if args.sizes in ("all", p[0])]
    (WORK / "out").mkdir(parents=True, exist_ok=True)
    (WORK / "tmp").mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(WORK / "tmp")  # the browser profile: the snap Chromium cannot write to /tmp
    server, base = (None, args.url.rstrip("/")) if args.url else serve(SITE)
    started = time.monotonic()
    try:
        async with async_playwright() as pw:
            # The build (~1 s) runs while the browser starts (~1 s).
            launch = pw.chromium.launch(executable_path=CHROMIUM)
            browser, _ = await asyncio.gather(launch, build() if args.build else asyncio.sleep(0))
            try:
                gate = asyncio.Semaphore(PARALLEL)
                jobs = []
                for phone in phones:
                    if not args.clock:
                        jobs.append(check_phone(browser, pw, base, phone, None, args.pages, args, gate))
                        continue
                    plain = [name for name in args.pages if name not in CLOCK_PAGES]
                    timed = [name for name in args.pages if name in CLOCK_PAGES]
                    if plain:
                        jobs.append(check_phone(browser, pw, base, phone, None, plain, args, gate))
                    if timed:
                        jobs += [
                            check_phone(browser, pw, base, phone, clock, timed, args, gate) for clock in args.clock
                        ]
                parity = now_js_parity(browser, base) if "index" in args.pages else asyncio.sleep(0, [])
                groups, parity_problems = await asyncio.gather(asyncio.gather(*jobs), parity)
                # One line per page, then phone, then clock.
                results = [r for name in args.pages for group in groups for r in group if r.page == name]
            finally:
                await browser.close()
    finally:
        if server:
            server.shutdown()
    ok = report(results)
    for problem in parity_problems:
        print(f"index   {problem}")
    ok = ok and not parity_problems
    if not args.no_shots:
        for name in args.pages:
            print(sheet(name, [r for r in results if r.page == name]))
    print(f"{len(results)} checks in {time.monotonic() - started:.1f} s: {'OK' if ok else 'PROBLEMS'}")
    return 0 if ok else 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "pages", nargs="*", default=PAGES, help=f"page names without .html (default: {' '.join(PAGES)})"
    )
    parser.add_argument("--sizes", choices=["all", "main", "android", "iphone", "desktop"], default="all")
    parser.add_argument("--no-shots", action="store_true", help="only the text report (fastest)")
    parser.add_argument("--full", action="store_true", help="shots of the whole page, not only the first screen")
    parser.add_argument("--build", action="store_true", help="build the pages and the CSS first")
    parser.add_argument("--url", help="check this site instead of site/, e.g. the live one")
    parser.add_argument(
        "--clock",
        type=datetime.fromisoformat,
        action="append",
        help="the page's fixed clock, e.g. 2026-12-04T22:00+02:00 (night); give it twice for day and night in one run",
    )
    args = parser.parse_args()
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
