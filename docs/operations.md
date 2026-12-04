# Operations

How to check that the site is healthy, the regular maintenance, and the known risks. The commands to run the project
locally are in the [README](../README.md#run-locally).

## Is it running?

- `gh run list --workflow pipeline.yml --limit 5`: a `pipeline` run (`workflow_dispatch`) at :17, :37 and :57 UTC,
  all green. A `deploy code (no ingest)` run after each merge into `main` is normal: it downloads nothing.
- The `data` branch has exactly one commit.
- "updated HH:MM" on Now is less than ~20 minutes old, on 7 days less than ~1 hour. A stale source shows as a warning icon in the header of Now.
- A missed run is caught up by the next run (every source that is overdue runs).

## The Cloudflare Worker

- Worker `mriaka-trigger` (free plan). Its code is [`trigger/worker.js`](../trigger/worker.js); it was pasted into
  the dashboard without a build step, so after a change to the file it must be pasted again.
- Cron Trigger `17,37,57 * * * *` (UTC) → `POST …/actions/workflows/pipeline.yml/dispatches` with `{"ref":"main"}`. An
  answer other than 204 throws an error, visible in the Worker logs.
- Secret `GH_DISPATCH_TOKEN`: a fine-grained GitHub token for this repository only, with one permission, "Actions:
  Read and write". Created on 2026-12-04 for one year: **it expires around 2027-12-04**, and then every run stops
  (401).

**Renew the token before it expires:**
1. GitHub → Settings → Developer settings → Fine-grained tokens: create a token with the same rights (this repository,
   Actions: Read and write).
2. Cloudflare → Workers & Pages → `mriaka-trigger` → Settings → Variables and Secrets: replace `GH_DISPATCH_TOKEN`.
3. Delete the old token.
4. Check the next run (:17, :37 or :57) with `gh run list`.

(The exact menu names are not checked.)

**If GitHub's cron works again:** `actions/runs?event=schedule` with `total_count` > 0 in another repository means
that `schedule` fires again; then it could come back to `pipeline.yml` as a fallback.

## Regular tasks

- **A new raw schema** (a source's columns change): remake the CI sample with
  `uv run python scripts/make_dbt_sample.py` and commit it.
- **A new chart type:** add the part to `scripts/echarts_entry.js`, run `scripts/build_echarts.sh`, commit
  `static/vendor/echarts.min.js`.
- **New app icons:** draw a new SVG under a new name, rename the files in `scripts/render_icons.sh`, the manifest,
  `base.html.j2` and `PRECACHE_STATIC` (`build.py`), run the script, commit the PNG files (`docs/frontend.md`, Icons).
- **A full re-download of an archive:** first make `data/raw` a copy of the current `data` branch (the push replaces
  the whole branch, so a partial `data/raw` would erase the other sources). Then run
  `uv run python -m mriaka.ingest backfill <name>` locally, check the data, and push with
  `scripts/push_data_branch.sh`, between two runs (a run that starts later replaces the branch again from
  its own checkout). Runs come every 20 minutes, so push right after a run has ended.

## Lighthouse with snap Chromium

`chrome-launcher` cannot start the snap Chromium by itself ("waiting for dynamic debugging port"). What works: start
Chromium with `--remote-debugging-port=9333` and a `--user-data-dir` under `~/snap/chromium/common/`, then run
`npx lighthouse@12 <url> --port=9333`.

To measure on a slow network: the Chromium network emulation does not slow down requests from the service worker,
and on `127.0.0.1` it does not slow down anything. Serve the site on the machine's network address with gzip, or add
the delay in the local server.

## Risks

| Risk | Effect | What protects |
|---|---|---|
| The Worker token expires (~2027-12-04) | no runs, the site freezes | renew it (above); the page shows "updated HH:MM" |
| Cloudflare or GitHub skips a run | "now" is 20 minutes older | the next run catches up; the page shows the time |
| One source fails | stale data from that source | the others still update the site; a warning icon on Now |
| Most sources are Open-Meteo | one provider outage hits many votes | each request fails on its own; the run is red only when every "now" and hourly source that ran failed |
| Two runs at once | a broken `data` branch | `concurrency` in `pipeline.yml` |
| The `data` branch is public | data with strict terms would be published | only sources whose licences allow it are stored there |
| NOAA stopped GHCN-Daily for Kyiv (2025-08-24) | the station's daily series comes only from GHCNh | the 7-of-8 block rule in [data-model.md](data-model.md#station-33345-one-vote) |
