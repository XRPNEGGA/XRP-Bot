# Unified XRP-Bot release for review

The desktop and mobile dashboard keep the exact stylesheet, palette, assets,
navigation, original card structure, input styles, and chart stroke and gradient
from `305cd35`. Session state, countdown, and quotes use the existing status
areas. The Markets chart uses the live and fallback feeds from `742e729`
with the baseline plot appearance. Dynamic values and labels necessarily differ
when the new functionality supplies additional information. The later
audit controls and research disclosures are carried forward from `f993bd0`
and `633ba7b`. The live strategy and risk thresholds are unchanged from those
approved revisions. Real-money execution is disabled.

## Preflight before approving either deployment

1. Record the current Northflank build ID and SHA, existing Streamlit source
   repository, branch and entrypoint, and existing service route and mount.
   Keep manual rollout controls. Northflank remains a single replica at
   **0.2 vCPU and 512 MB** with the same **`/data`** mount. Leave the standalone
   recorder service idle.
2. Arrange a maintenance window with entries disabled and existing positions
   settled if practical. Confirm the paper checkpoint at the **existing**
   `PAPER_STATE_PATH` is on `/data`. Keep the existing paper token, port,
   route, hostname, OAuth, owner settings and any approved Kalshi read-only
   settings. Take a dated, consistent pre-upgrade backup of the volume or
   arrange an authorized export while stopped, including existing SQLite
   sidecars, paper checkpoints and any halt marker. Verify restore access
   before any production change. Preserve the old image and command.
3. Verify the historically reported 5.9 GiB available is still current.
   The recorder uses `/data/xrp-public-recorder/events.sqlite`, separate
   from paper JSON and its history index. It is CPU-niced, has a 192 MiB
   virtual-address-space cap, and shuts itself off at a sampled 1 GiB free
   space reserve or 512 MiB journal and sidecar cap. The reserve is not a
   filesystem quota. The 24-hour target depends on actual storage growth.

## Northflank first, after approval

Use the existing worker. Keep its private HTTP route and health check. For
Buildpack select repository `XRPNEGGA/XRP-Bot`, branch
`review/unified-dashboard-recorder`, root context `/`, and
`heroku/builder:24`. Verify Python 3.11.x and dependencies in the build log and
select the reviewed commit manually. In **CMD Override**, use **Custom command**
with the Buildpack launcher retained.

```sh
python -u -m prospective.colocated --mount /data --poll-seconds 3
```

Confirm the existing paper account balances, positions and history, the
real-mode lock, and readiness before enabling new entries. Verify the
authenticated routes `/state`, `/control`, `/paper-history`,
`/paper-chart`, and the Kalshi read-only routes used by the app. Use a
read-only check in the worker shell for the recorder. Repeat after a minute.

```sh
df -h /data
python -c 'import sqlite3; d=sqlite3.connect("file:/data/xrp-public-recorder/events.sqlite?mode=ro",uri=True); print(d.execute("SELECT kind,COUNT(*),MAX(receipt_ms) FROM events GROUP BY kind").fetchall())'
```

Watch memory, CPU throttling, I/O, API errors and session timing during
historical initialization and active paper operation. Validate a controlled
45-minute paper session. Test one-second sampling separately after the
three-second configuration demonstrates headroom. No open position should
be abandoned to change cadence.

## Existing Streamlit app second, after approval

The app's existing entrypoint remains `app.py`. Keep its existing app record
and subdomain `xrp-bot.streamlit.app`. Once the matching Northflank worker
passes checks, update the GitHub branch the existing app already follows
through your normal approved release process to the reviewed unified tree.
If that branch is `main`, update `main` only after approval and matching
worker verification. Keep the same `PAPER_SERVICE_URL`,
`PAPER_SERVICE_TOKEN`, OAuth and `KALSHI_OWNER_EMAIL` values. There is no need
to delete/recreate the app or change its URL. Verify the existing URL,
five navigation views, approved controls and session timing, charts and
owner-only read views. Real mode stays locked.

## Rollback

- If only the recorder causes resource pressure, first let paper sessions
  finish or stop new entries and allow positions to resolve. Restart **the
  same unified worker build** with its original worker command
  `python worker.py`. Keep `/data`, `PAPER_STATE_PATH`, token, and route.
  The paper engine preserves all unified session, ledger and history data.
  Recorder files can stay in place. Streamlit can stay on the unified tree.
- If the UI causes an issue, revert the source change on the same connected
  Streamlit branch after approval. Keep the existing app and secrets. A
  prior UI may omit features, so verify functional compatibility before
  enabling entries.
- A complete downgrade to the legacy `d59ffd5` or `13bef0f` worker is an
  emergency rollback. The legacy worker can drop newer checkpoint fields
  when saving. Stop sessions and settle positions before switching, preserve
  a full copy of post-upgrade state, and reconcile all paper activity with
  the legacy state before enabling entries. The pre-upgrade backup is a
  rollback artifact, never a substitute for preserving newer paper history.
  Do not point the unified dashboard at the legacy API as a completed rollback.

## Local verification

- The stylesheet matches `305cd35` byte for byte, and the frontend assets
  are identical. Chromium exercised the countdown, stale/reconnect behavior
  and navigation at widths of 320, 375, 390 and 430 px. WebKit was unavailable.
- 135 application and supervisor tests, five standalone ledger tests, and
  inline JavaScript syntax checks passed. The accelerated Every Market
  eligible cases completed 3, 4, 20, 48, 96 and 192 trades for 45 minutes,
  1, 5, 12, 24 and 48 hours. Synthetic fault cases also completed their checks.
- A checkpoint generated with the actual `d59ffd5` implementation retained
  its cash, spending, closed trade and open position in the unified worker.
  An upgrade save preserved all original checkpoint fields and the next
  restart reopened it. The matching worker's authenticated paper chart,
  paper history, state and Kalshi read-only routes responded. An old trade
  can have no archived chart when its historical quotes were never recorded.
- With the worker idle, the three-second public-feed recorder test captured
  six books, 1,000 Kalshi trades and 19 XRP trades over about 16 seconds.
  Worker and recorder peak RSS were about 34 MB and 39 MB. Combined child
  CPU time was 1.76 seconds on a 0.2 vCPU local quota. Local memory limit
  was 8 GiB. A deliberate recorder restart on the same journal preserved
  earlier rows and appended new observations while the worker stayed up.
  The sample includes initial trade backfill. Neither sustained hosted
  memory and storage headroom nor training-time peaks were established.

## Buildpack recorder startup fix

If the worker starts but the recorder reports missing `libpython3.11.so.1.0`,
the Python subprocess lost the loader search path supplied by the Heroku
Buildpack launcher. Use the build from `fix/recorder-buildpack-loader` for
this correction. The supervisor forwards `LD_LIBRARY_PATH` and
`VIRTUAL_ENV` from the existing launcher environment and still filters
paper and Kalshi credentials out of the recorder environment.

After approval, keep automatic deployment off, build the fix from root using
the existing Heroku Buildpack settings, and select the successful build
manually in the same Northflank worker. In **CMD Override → Custom command**,
retain the Buildpack launcher and use:

```sh
python -u -m prospective.colocated --mount /data --poll-seconds 3
```

Paste two ASCII hyphens before each option. Preserve the existing settings,
replica, mount and state path. The recorder reuses its directory and creates
the journal if it is absent. No Streamlit source update is needed. Confirm
the loader error no longer appears, then repeat the read-only SQLite query
above to verify that counts and receipt times advance. If the recorder must
be paused, use the same worker build with `python worker.py`.
