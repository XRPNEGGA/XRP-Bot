# History performance and deployment review

## Changes

The worker's regular response contains cash, equity, positions, performance,
session and market information, a short recent-trade summary, and recent
skip reasons. The full skip audit can be requested from the comparison
panel. Ordinary polling sends no full transaction ledger or historical chart
series. An open position still carries the observed points needed for its
current chart.

The worker stores a derived SQLite index at
`${PAPER_STATE_PATH}.history.sqlite3` on the existing persistent mount.
Paper checkpoints remain the source of truth for ledger/account recovery.
Committed closes and ledger records are indexed by account, view, timestamp
and sequence. Paper history uses a 50-row keyset page with timestamp and
sequence as its cursor. The sequence breaks ties from same-timestamp
transactions and provides a clock-independent order for undated legacy
records. Exports request the entire matching result only on demand.
Open positions and pending reservations come from the live worker account.
Financial history stays in the checkpoints independently of chart retention.

The worker archives genuine, sampled quote series when positions close,
keyed by paper account and closed trade. The chart endpoint serves only
one retained series, with entry, exit and time metadata. It retains points
for 30 days from the most recent observation, expires old rows, and does
not recreate observations removed by earlier revisions. A per-position
sample is at least ten seconds apart, with up to 96 retained points. A
recent chart survives a worker restart even after its short checkpoint
copy rotates out. SQLite can reuse freed pages. File size need not shrink
immediately as retention expires.

The same cash source drives the top banner and Balance Cash field.
Navigation selection, mode, primary paper account, filter and amount visibility
are browser preferences. They survive refresh and do not submit control
requests. Expanded transaction cards are kept during the loaded page session.

## Local fixture benchmarks

Python 3.11.18, on the current workspace, using three populated independent
paper accounts. Worker times are median generation plus JSON serialization
over seven warm runs. Browser timings include local Chrome/Playwright actions
and rendering with a mocked Streamlit component transport, one pass per
fixture. JS heap is the page's CDP-reported used heap after opening history,
filtering and charting. These figures exclude hosted transport, TLS and
production user traffic.

| Closed trades across accounts | Poll bytes / ms | Closed page bytes / ms | Purchase filter bytes / ms | Single chart bytes / ms | SQLite + checkpoints |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 3,077 / 0.063 | 10,497 / 0.498 | 10,185 / 0.542 | 2,877 / 0.418 | 0.68 MB |
| 1,000 | 3,085 / 0.066 | 15,515 / 0.640 | 15,039 / 0.581 | 2,877 / 0.261 | 2.22 MB |
| 9,000 | 3,092 / 0.067 | 15,566 / 0.749 | 15,090 / 0.649 | 2,877 / 0.282 | 16.63 MB |
| 30,000 | 3,097 / 0.060 | 15,567 / 0.633 | 15,141 / 0.550 | 2,877 / 0.295 | 53.96 MB |

The previous 9,000-trade poll was 6,746,236 bytes and took 188 ms to generate
and serialize. The new fixture poll is about 99.95% smaller. At two-second
polling, uncompressed worker state alone would be about 5.57 MB per hour,
down from 12.14 GB per hour at the previous size. Active chart samples,
session detail, public market data and user-requested history can add payload.
The measured chart is a 55-point sample.

| Trades | Initial page / first history (ms) | Filter / chart (ms) | Browser JS heap |
| ---: | ---: | ---: | ---: |
| 100 | 395 / 209 | 31 / 102 | 3.92 MB |
| 1,000 | 278 / 214 | 41 / 129 | 4.22 MB |
| 9,000 | 313 / 218 | 23 / 114 | 4.20 MB |
| 30,000 | 313 / 209 | 34 / 82 | 4.23 MB |

Initial index construction ranged from 28 ms at 100 trades to 1.42 seconds
at 30,000. The benchmark seeds 72 recent chart series in each larger data
set. A conservative upper estimate for chart samples alone is about 40 MB
of raw JSON for three accounts at one trade per window for 30 days, with
96 compact points per chart. Budget about 100 MB of free volume for the
initial 30,000-trade dataset plus a full chart month, and confirm extra
headroom for SQLite's journal, atomic checkpoints, growth and backups.
The fixture did not measure the deployed volume's free space or I/O.
No additional service or volume is required by the code.

The full paper checkpoints and on-demand exports can grow with financial
history. A new ledger mutation currently rebuilds the projected ledger
rows in memory to update the index, even though it writes only the new
rows. This cost is off the normal unchanged polling path. Real history
pages use Kalshi records cached by the worker within its API retrieval
bounds, with generation checks before advancing offsets. A refresh may
restart Real pagination. Incomplete sources remain labeled.

## Security and tests

Worker history routes require the existing bearer credential and send
`Cache-Control: no-store`. Paper routes accept only the three named paper
accounts. Streamlit authorizes every Real history and export request using
the verified owner email and does not pass private credentials to the iframe.
Reports retain honest unavailable states for Real credit, historical
balance-after-transaction and Real 24-hour returns. Production Kalshi
authentication remains unverified. Use the
[owner verification procedure](BALANCE_COMPLETION_REPORT.md#owner-only-kalshi-verification-after-approval).

Repeat with:
```sh
python -m unittest discover -s tests -v
python -m unittest -v test_demo_ledger
python -m compileall -q .
python -m validation.every_market_sessions /tmp/xrp-session-results
python -m validation.history_performance /tmp/xrp-history-fixtures
node validation/history_mobile.cjs /tmp/xrp-history-fixtures
```
The mobile integration requires Playwright and Chromium. Set
`XRPBOT_CHROMIUM` if Chromium is installed outside `/usr/bin/chromium`.
The complete Python 3.11.18 suite passed 106 tests in 8.933 seconds, including
the dashboard's JavaScript syntax check. All five standalone ledger tests,
Python compilation, and the four mobile Chromium fixtures passed.
The accelerated session summary matches the prior fixture outputs for
45 minutes, 1 hour, 5 hours, 24 hours and 48 hours. It does not measure
hosted uptime or forward profitability.

## Deployment checklist after approval

1. Choose a single reviewed Git SHA for both hosts. PR #3 is stacked on
   `paper-entry-timing`. Approve and integrate the prerequisite and
   upgrade only if deploying from the existing `main` ref.
2. In Northflank open the existing XRP worker service. Keep one replica,
   the current persistent volume and startup command `python worker.py`.
   Confirm `PAPER_STATE_PATH` points to a writable file on the volume.
   Keep `PAPER_PORT` (8080 by default), the existing TLS route and
   `PAPER_SERVICE_TOKEN`. If using Real read-only viewing, keep the worker
   private `KALSHI_READ_KEY_ID` and mounted `KALSHI_READ_KEY_FILE`.
3. Stop paper activation and allow outstanding positions to close if
   practical. Before switching builds, pause the worker and make a dated copy
   of `PAPER_STATE_PATH`, its `.comparison.json` sibling, and the
   `.history.sqlite3` file if it exists. Verify the backup can be read.
   Deploy the approved build. The new worker creates and populates the
   index on the existing mount. Leave all checkpoints in place.
4. In Streamlit Community Cloud select the same reviewed source for the
   existing app with entry point `app.py`. Verify
   `PAPER_SERVICE_URL` is the worker's HTTPS URL and the matching
   `PAPER_SERVICE_TOKEN` is present. Preserve the owner OAuth configuration,
   verified `KALSHI_OWNER_EMAIL`, and OAuth callback for the deployed URL.
   Reboot the app if it does not rebuild automatically.
5. In the mobile interface check all five pages and the persistent cash
   banner. Compare Cash and equity separately, reload on Market Comparison
   and verify selection, try one history page, one chart, and a CSV export.
   Verify the indexed history against the persisted ledger, and verify Real
   locks and owner isolation using the linked procedure.
6. With sufficient virtual cash, start one 45-minute paper comparison using
   $5 per trade and a $15 cap per account. The worker schedules three
   consecutive full XRP windows. Close the dashboard after observing
   session state and restart the worker once while the session is active.
   Confirm countdown, cash, history, position and chart recovery, then
   verify expiry and reconcile every fill or skip. Paper safeguards can
   cause a skip. Do not force a trade in any of the three windows.

For rollback, stop new paper entries, preserve any open-position and financial
records, and take a new backup. Pin both hosts to the prior matched SHA.
Keep the SQLite file even if the older build does not read it, since it
contains observations outside the older checkpoint chart window. Verify
cash, positions and ledger continuity before further entries. Use a prior
checkpoint backup only after reconciling all activity since it was made.

## Forward paper validation

After the authorized hosted smoke test, freeze the candidate strategy and
cost assumptions. Collect at least 30 days of prospective results and extend
the run if statistical evidence is insufficient. Keep Every Market, Selective,
baseline and no-trade results separate. Use identical observations for
strategies under comparison. Report matched net P&L after fees, drawdown,
participation, depth-limited execution quality, skip reasons and prediction
calibration by time remaining, contract price and market conditions. Keep
real-money execution disabled throughout.
