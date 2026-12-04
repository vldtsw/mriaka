// Cloudflare Worker: starts the pipeline every 20 minutes through the GitHub API.
//
// Why: GitHub's own `schedule` trigger created no run for this repository (2026-12-04), and many repositories
// report the same since 2026-08 (https://github.com/orgs/community/discussions/206019). A `workflow_dispatch`
// run starts within seconds, so an outside clock calls it.
//
// Set up in the Cloudflare dashboard (free plan; the code is pasted, no build step):
// - Cron Trigger: "17,37,57 * * * *" (Cloudflare cron is UTC): :17 is away from the busy :00; every run downloads
//   the "now" sources, the :17 run also the hourly ones (src/mriaka/ingest/runner.py decides what is due).
// - Secret GH_DISPATCH_TOKEN: a fine-grained GitHub token for this repository only, with the one permission
//   "Actions: Read and write". It can start and cancel runs of this public repository, nothing more.
//
// A failed call throws, so Cloudflare logs the invocation as an error. A missed run is caught up by the next one:
// the ingest runner downloads every source whose last success is older than its last planned time.

const DISPATCH_URL = "https://api.github.com/repos/vldtsw/mriaka/actions/workflows/pipeline.yml/dispatches";

export default {
  async scheduled(controller, env, ctx) {
    const response = await fetch(DISPATCH_URL, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "mriaka-hourly-trigger", // the GitHub API refuses requests without one
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref: "main" }), // only `main` deploys the site and writes the `data` branch
    });
    // 204 No Content = the run is created.
    if (response.status !== 204) {
      throw new Error(`GitHub answered ${response.status}: ${await response.text()}`);
    }
    console.log(`pipeline.yml dispatched on main (cron ${controller.cron})`);
  },
};
