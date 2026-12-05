// Charts: draws every [data-chart] block (the `chart` macro in templates/_macros.html.j2) with ECharts.
// ECharts is about 200 KB gzip, much more than the rest of a page, and most charts are below the first screen.
// So it is loaded only when the first chart comes near the screen, and only once for all charts of the page.
// A page with a chart on the first screen (7 days, Months) also preloads it in <head>: the download then starts
// with the HTML, and the script below gets it from that download (same URL, no CORS mode).
// The chart options are ready-made JSON (mriaka/charts.py) inside the page, next to each block
// (<script type="application/json" id="chart-<name>">): no request for them, so on a repeat visit a chart waits only
// for ECharts, which the service worker has in its cache. This script does not change the options, except for the
// animation, the minus sign and the equal sides (see below). Without JavaScript the page still shows each chart's
// text summary.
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
  const resizer = new ResizeObserver((entries) =>
    entries.forEach((entry) => {
      const chart = charts.get(entry.target);
      if (!chart) return;
      // observe() itself makes one call at once, with the size the chart already has. A resize() then would draw
      // the end state at once and cut the start animation (recorded 2026-12-05), so only a real change redraws.
      const { width, height } = entry.contentRect;
      if (Math.abs(width - chart.getWidth()) < 1 && Math.abs(height - chart.getHeight()) < 1) return;
      chart.resize();
      fitSides(chart); // a new width can change the labels, and so the room ECharts keeps for them
    }),
  );

  // A laptop zooms the whole page (templates/base.html.j2 sets --zoom, design.css `html { zoom }`). ECharts reads the
  // mouse position from the event's offsetX/offsetY, and under the zoom Chromium gives them in screen pixels, not in
  // the chart's own pixels: the tooltip showed Thursday with the mouse on Wednesday (measured 2026-12-05, offsetX 100
  // on a canvas 400 px wide, 515 px on the screen). So before ECharts sees a mouse event, its position is set again
  // in the chart's pixels: (screen position − element's screen edge) × layout width / screen width. This does not
  // depend on how a browser reports offsetX; layerX gets the same value (ECharts reads it in Firefox).
  const pageZoom = () => Number(document.documentElement.style.getPropertyValue("--zoom")) || 1;
  const MOUSE_EVENTS = ["pointerdown", "pointermove", "pointerup", "pointerout", "mousedown", "mousemove", "mouseup",
    "mouseout", "click", "dblclick", "contextmenu", "wheel"];
  const unzoomMouse = (event) => {
    const target = event.target;
    if (pageZoom() === 1 || !(target instanceof HTMLElement) || !target.offsetWidth) return;
    const box = target.getBoundingClientRect();
    const x = ((event.clientX - box.left) * target.offsetWidth) / box.width;
    const y = ((event.clientY - box.top) * target.offsetHeight) / box.height;
    for (const [key, value] of [["offsetX", x], ["layerX", x], ["offsetY", y], ["layerY", y]]) {
      Object.defineProperty(event, key, { value, configurable: true });
    }
  };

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

  // A real minus sign: ECharts writes a negative number with the hyphen "-" ("-2°"), and a string template such as
  // "{value}°" cannot change that. So each template string of the option becomes a function that fills the same
  // placeholders that the Python code uses ({value} on an axis; {a} series, {b} category, {c} value, each with an
  // optional series number, in a tooltip or a label) and writes "−" (U+2212) before a negative number. A label
  // made in Python has no placeholders and stays the same; a tooltip without a template gets a value formatter.
  const MINUS = "−";
  const text = (value) => (value == null ? "–" : String(value).replace(/^-(?=\d)/, MINUS));
  const fill = (template) => (arg) =>
    typeof arg === "object"
      ? template.replace(/\{([abc])(\d*)\}/g, (_, key, index) => {
          const item = [].concat(arg)[Number(index || 0)];
          return item ? text({ a: item.seriesName, b: item.name, c: item.value }[key]) : "";
        })
      : template.replaceAll("{value}", text(arg));
  const withMinusSigns = (node) => {
    if (Array.isArray(node)) node.forEach(withMinusSigns);
    else if (node && typeof node === "object") {
      for (const [key, value] of Object.entries(node)) {
        if (key === "formatter" && typeof value === "string") node[key] = fill(value);
        else withMinusSigns(value);
      }
    }
    return node;
  };

  // Equal sides (user, 2026-12-05): whatever the chart draws (the plot, the axis labels) starts and ends EDGE px
  // inside the canvas, so 16 px inside the card on both sides. ECharts cannot be told this: its containLabel keeps
  // room for an x-axis label of the first or last category even when that label is hidden, and for the widest
  // y-axis label it can imagine, so the gap on the right was 16-24 px and changed with the data. So after a layout
  // the gaps are measured and the grid moves by the difference; moving it can move the x-axis labels, so it is
  // measured again (the second pass changes about 1 px, a third nothing that shows).
  const EDGE = 8;
  const drawnSides = (chart) => {
    const plot = chart.getModel().getComponent("grid", 0)?.coordinateSystem?.getRect();
    if (!plot) return undefined;
    let left = plot.x;
    let right = plot.x + plot.width;
    for (const el of chart.getZr().storage.getDisplayList()) {
      if (!el.style?.text || el.ignore || el.invisible) continue;
      const box = el.getBoundingRect().clone();
      if (el.transform) box.applyTransform(el.transform);
      left = Math.min(left, box.x);
      right = Math.max(right, box.x + box.width);
    }
    return { left, right: chart.getWidth() - right };
  };
  const fitSides = (chart) => {
    // Keep the labels that ECharts chose: with an automatic interval, a plot a few px narrower can show other
    // labels (another last date), which moves the right edge again, and the passes never settle (months-outlook).
    const xAxis = chart.getModel().getComponent("xAxis", 0)?.axis;
    if (xAxis?.type === "category" && xAxis.model.get(["axisLabel", "interval"]) === "auto") {
      chart.setOption({ xAxis: { axisLabel: { interval: xAxis.calculateCategoryInterval() } } });
    }
    for (let pass = 0; pass < 3; pass++) {
      const grid = chart.getOption().grid?.[0];
      const sides = drawnSides(chart);
      if (!grid || !sides || typeof grid.left !== "number" || typeof grid.right !== "number") return;
      const left = grid.left + EDGE - sides.left;
      const right = grid.right + EDGE - sides.right;
      if (Math.abs(left - grid.left) < 0.5 && Math.abs(right - grid.right) < 0.5) return;
      chart.setOption({ grid: { left, right } });
    }
  };

  const draw = async (block) => {
    try {
      const option = readOption(block.dataset.chart);
      const echarts = await loadLibrary();
      // Moving lines can make some readers dizzy; the operating system setting turns them off.
      if (reducedMotion.matches) option.animation = false;
      withMinusSigns(option);
      if (option.tooltip && !option.tooltip.formatter) option.tooltip.valueFormatter = text;
      // Under a page zoom the canvas is drawn with zoom × more pixels, so it is sharp, not stretched (a window
      // resized later keeps the first zoom's pixels until the page is opened again).
      const chart = echarts.init(block, null, { renderer: "canvas", devicePixelRatio: devicePixelRatio * pageZoom() });
      // Capture: on the block, so it runs before ECharts' own listeners inside it.
      MOUSE_EVENTS.forEach((type) => block.addEventListener(type, unzoomMouse, { capture: true, passive: true }));
      charts.set(block, chart);
      // fitSides moves the grid with setOption, and ECharts animates that move: during the start animation the plot
      // slid sideways for 300 ms and was measured while it moved, so the sides came out uneven (8 and 11 px,
      // recorded 2026-12-05). So the sides are fitted on a drawing without animation; then the chart is cleared and
      // drawn once more, with the fitted grid, and only this drawing has the start animation.
      chart.setOption({ ...option, animation: false });
      fitSides(chart);
      const fitted = chart.getOption();
      option.grid = { ...option.grid, left: fitted.grid[0].left, right: fitted.grid[0].right };
      const xAxis = [].concat(option.xAxis ?? [])[0];
      const interval = fitted.xAxis?.[0]?.axisLabel?.interval;
      if (xAxis && typeof interval === "number") xAxis.axisLabel = { ...xAxis.axisLabel, interval };
      // No animation for a later change either: after a resize fitSides measures at once, and an animated grid
      // would still be moving (the right side came out 25-67 px instead of 8 at a new width, 2026-12-05).
      option.animationDurationUpdate = 0;
      chart.clear();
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
