# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright==1.65.3", "pillow>=12"]
# ///
"""Check the built site (site/) on 10 phones: a text report for every page and phone, and one picture per page.

    uv run scripts/screens.py [page ...] [--sizes all|main|android|iphone] [--no-shots] [--full] [--build] [--url URL]
                              [--clock 2026-12-04T22:00+02:00]

The main phone is the owner's Pixel 7a (in Chrome and as an installed app, rows marked `*`): the design is made for
it. The one-screen pages (Now, 7 days, Sources) must fit its screen; on the other phones they may scroll, but
nothing may pass the right edge.

The phones are Playwright device presets (user agent, touch, the viewport the browser really shows, without its
bars), always on Chromium. The report says, for each page and phone:
- `fits` or `+N px`: how much the page is higher than the screen (it scrolls by N px);
- overflow: content that passes the right edge of the screen (a sideways scroll, a cut card), with the elements;
- clipped: text cut by `overflow: hidden` or an ellipsis;
- errors: console errors, page errors and failed requests.
The exit code is 1 when there is an overflow, an error, or a one-screen page that does not fit the main phone. Pictures: one sheet per page (Android row, iPhone row),
also at half size, in ~/snap/chromium/common/mriaka-shot/out/ (the snap Chromium can write only under ~/snap).

The site is served over HTTP (as on GitHub Pages: the service worker and the requests work as live). Charts are
drawn without animation (`prefers-reduced-motion`, see static/charts.js), so the script waits for a drawn chart,
never for a fixed time. Run `--build` (or `python -m mriaka.build` and `scripts/tailwind.sh`) after a template change.

`--clock` fixes the page's clock: static/now.js moves Now to the time the page is opened, and at night the sun card
has one more line (the moon), so a check without it depends on the hour it runs. CI runs it by day and at night.
The browser is the snap Chromium when it is there (the laptop), else Playwright's own (`playwright install chromium`,
GitHub Actions).
"""

from __future__ import annotations

import argparse
import asyncio
import functools
import http.server
import os
import subprocess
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
PAGES = ["index", "7-days", "months", "history"]
PARALLEL = 8
ONE_SCREEN = {"index", "7-days", "sources"}  # must fit the main phone's screen (docs/frontend.md)
MAIN = {"Pixel 7a", "Pixel 7a app"}  # the owner's phone: the design is made for it

# (row, label, Playwright preset, viewport height override). The main phone comes first.
PHONES = [
    ("android", "Pixel 7a", "Pixel 7a", None),
    ("android", "Pixel 7a app", "Pixel 7a", 915),  # installed as an app: no address bar, the whole screen
    ("android", "Galaxy S24", "Galaxy S24", None),
    ("android", "Galaxy A55", "Galaxy A55", None),
    ("android", "Pixel 9 Pro XL", "Pixel 9 Pro XL", None),
    ("android", "Pixel 10", "Pixel 10", None),
    ("iphone", "iPhone 17 Pro Max", "iPhone 17 Pro Max", None),
    ("iphone", "iPhone 16 Plus", "iPhone 16 Plus", None),
    ("iphone", "iPhone 17", "iPhone 17", None),
    ("iphone", "iPhone 16e", "iPhone 16e", None),
]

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
  const html = document.documentElement;
  return { height: html.scrollHeight, screen: innerHeight, wide: html.scrollWidth > width, zoomed: innerWidth > width, overflow: outer, clipped };
}
"""


@dataclass
class Result:
    page: str
    phone: str
    size: str
    extra: int = 0  # px the page is higher than the screen
    overflow: list[str] = field(default_factory=list)
    clipped: list[str] = field(default_factory=list)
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


async def check(browser: Browser, pw: Playwright, base: str, page_name: str, phone: tuple, args, gate) -> Result:
    _, label, preset, height = phone
    device = {k: v for k, v in pw.devices[preset].items() if k not in ("default_browser_type", "device_scale_factor")}
    if height:
        device["viewport"] = {**device["viewport"], "height": height}
    size = f"{device['viewport']['width']}x{device['viewport']['height']}"
    result = Result(page_name, label, size)
    async with gate:
        context = await browser.new_context(**device, device_scale_factor=1, reduced_motion="reduce")
        try:
            page = await context.new_page()
            page.on("console", lambda m: m.type == "error" and result.errors.append(f"console: {m.text[:120]}"))
            page.on("pageerror", lambda e: result.errors.append(f"page error: {str(e)[:120]}"))
            page.on("requestfailed", lambda r: result.errors.append(f"request failed: {r.url.removeprefix(base)}"))
            if args.clock:
                await page.clock.set_fixed_time(args.clock)
            await page.goto(f"{base}/{page_name}.html", wait_until="load")
            m = await page.evaluate(MEASURE_JS, {"full": args.full, "width": device["viewport"]["width"]})
            result.extra = m["height"] - m["screen"]
            wide = m["wide"] or m["zoomed"]
            result.overflow = m["overflow"] or (["the page is wider than the screen"] if wide else [])
            result.clipped = m["clipped"]
            if not args.no_shots:
                result.shot = WORK / "out" / f"{page_name}-{label.replace(' ', '_')}.png"
                await page.screenshot(path=str(result.shot), full_page=args.full)
        finally:
            await context.close()
    return result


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
    phone_w = max(len(f"{r.phone} {r.size}") for r in results)
    for r in results:
        height = "fits" if r.extra <= 0 else f"+{r.extra} px"
        too_high = r.phone in MAIN and r.page in ONE_SCREEN and r.extra > 0
        problems = ["TOO HIGH for the main phone"] if too_high else []
        problems += [f"OVERFLOW {', '.join(r.overflow[:3])}"] if r.overflow else []
        problems += [f"clipped {', '.join(r.clipped[:3])}"] if r.clipped else []
        problems += [f"ERRORS {'; '.join(r.errors[:3])}"] if r.errors else []
        ok &= not (too_high or r.overflow or r.errors)
        mark = "*" if r.phone in MAIN else " "
        phone = f"{r.phone} {r.size}"
        print(f"{r.page:<{page_w}} {mark} {phone:<{phone_w}}  {height:>8}  {' | '.join(problems)}".rstrip())
    return ok


async def run(args) -> int:
    if args.sizes == "main":
        phones = [p for p in PHONES if p[1] in MAIN]
    else:
        phones = [p for p in PHONES if args.sizes in ("all", p[0])]
    (WORK / "out").mkdir(parents=True, exist_ok=True)
    (WORK / "tmp").mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(WORK / "tmp")  # the browser profile: the snap Chromium cannot write to /tmp
    server, base = (None, args.url.rstrip("/")) if args.url else serve(SITE)
    started = time.monotonic()
    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(executable_path=CHROMIUM)
            try:
                gate = asyncio.Semaphore(PARALLEL)
                jobs = [check(browser, pw, base, name, phone, args, gate) for name in args.pages for phone in phones]
                results = await asyncio.gather(*jobs)
            finally:
                await browser.close()
    finally:
        if server:
            server.shutdown()
    ok = report(results)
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
    parser.add_argument("--sizes", choices=["all", "main", "android", "iphone"], default="all")
    parser.add_argument("--no-shots", action="store_true", help="only the text report (fastest)")
    parser.add_argument("--full", action="store_true", help="shots of the whole page, not only the first screen")
    parser.add_argument("--build", action="store_true", help="build the pages and the CSS first")
    parser.add_argument("--url", help="check this site instead of site/, e.g. the live one")
    parser.add_argument(
        "--clock", type=datetime.fromisoformat, help="the page's fixed clock, e.g. 2026-12-04T22:00+02:00 (night)"
    )
    args = parser.parse_args()
    if args.build:
        subprocess.run(["uv", "run", "--project", str(ROOT), "python", "-m", "mriaka.build"], cwd=ROOT, check=True)
        subprocess.run(["scripts/tailwind.sh"], cwd=ROOT, check=True)
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
