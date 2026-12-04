// The parts of ECharts that the site uses (scripts/build_echarts.sh bundles this file into
// src/mriaka/static/vendor/echarts.min.js). A chart option that needs another part (a scatter series, the
// dataZoom slider, ...) draws nothing until the part is added here and the script is run again.
import { use } from "echarts/core";
import { BarChart, LineChart } from "echarts/charts";
import {
  DataZoomInsideComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  TooltipComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

use([
  LineChart,
  BarChart,
  GridComponent,
  TooltipComponent,
  DataZoomInsideComponent,
  MarkLineComponent,
  MarkAreaComponent,
  LegendComponent,
  CanvasRenderer,
]);

// The bundle's exports become the global `echarts` (esbuild --global-name). charts.js needs only init: the options
// are JSON, so no other ECharts function is called from the page. Exporting the whole core API (export *) would
// keep all of it in the bundle (+5 KB gzip, measured).
export { init } from "echarts/core";
