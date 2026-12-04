// Charts: draws every [data-chart] block (the `chart` macro in templates/_macros.html.j2) with ECharts.
// ECharts is about 200 KB gzip, much more than the rest of a page, and most charts are below the first screen.
// So it is loaded only when the first chart comes near the screen, and only once for all charts of the page.
// A page with a chart on the first screen (7 days, Months) also preloads it in <head>: the download then starts
// with the HTML, and the script below gets it from that download (same URL, no CORS mode).
// The chart options are ready-made JSON (mriaka/charts.py) inside the page, next to each block
// (<script type="application/json" id="chart-<name>">): no request for them, so on a repeat visit a chart waits only
// for ECharts, which the service worker has in its cache. This script does not change the options, except for the
// animation (see below). Without JavaScript the page still shows each chart's text summary.
(() => {
  const blocks = document.querySelectorAll("[data-chart]");
  if (!blocks.length) return;

  const LIBRARY = "static/vendor/echarts.min.js";
  const ERROR_TEXT = "The chart could not load.";
  // Start a little before the chart scrolls into view, so it is drawn when the reader gets there.
  const NEAR_SCREEN = "200px 0px";
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  // One promise for the whole page: several charts that come into view together share one download.
  let library;
  const loadLibrary = () =>
    (library ??= new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = LIBRARY;
      script.async = true;
      script.onload = () => (window.echarts ? resolve(window.echarts) : reject(new Error("no echarts global")));
      script.onerror = () => reject(new Error(`could not load ${LIBRARY}`));
      document.head.append(script);
    }));

  const readOption = (name) => {
    const data = document.getElementById(`chart-${name}`);
    if (!data) throw new Error(`no option #chart-${name} in the page`);
    return JSON.parse(data.textContent);
  };

  // ECharts draws on a canvas of a fixed size, so it must be told when its block changes width
  // (a turned phone, a resized window). ResizeObserver sees both, and calls back at most once per frame.
  // (Every browser that runs this script, with its `??=`, also has ResizeObserver and IntersectionObserver.)
  const charts = new Map();
  const resizer = new ResizeObserver((entries) => entries.forEach((entry) => charts.get(entry.target)?.resize()));

  const showError = (block, error) => {
    console.error("chart", block.dataset.chart, error);
    charts.get(block)?.dispose();
    charts.delete(block);
    const text = document.createElement("p");
    text.className = "text-sm text-muted"; // classes the templates use, so styles/app.css has them
    text.textContent = ERROR_TEXT;
    block.style.display = "grid";
    block.style.placeItems = "center";
    block.replaceChildren(text);
  };

  const draw = async (block) => {
    try {
      const option = readOption(block.dataset.chart);
      const echarts = await loadLibrary();
      // Moving lines can make some readers dizzy; the operating system setting turns them off.
      if (reducedMotion.matches) option.animation = false;
      const chart = echarts.init(block, null, { renderer: "canvas" });
      charts.set(block, chart);
      chart.setOption(option);
      resizer.observe(block);
    } catch (error) {
      showError(block, error);
    }
  };

  const watcher = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        watcher.unobserve(entry.target);
        draw(entry.target);
      }
    },
    { rootMargin: NEAR_SCREEN },
  );
  blocks.forEach((block) => watcher.observe(block));
})();
