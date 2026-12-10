# XRP-Bot interface, iPhone and standby review

## Interface and financial records

The dashboard retains its five views and global cash banner. The new navigation
order is **Control, Markets, Balance, Performance, Modes**. The selected item
uses blue icon and label color without a selection box. All other items use
lavender. Control uses editable decimal fields in the existing trade amount
and session limit cards. The original default is $5. The existing paired paper
controls still run Every Market and Selective together with isolated budgets,
and their duration remains explicit. Selecting a primary account is a display
preference. Baseline activation retains its independently managed session and
explicit stop rather than taking the paired session's duration.

Markets contains the price, one-minute move, candle chart, source label,
contract and public quote in that order. Performance keeps the three-column
summary ahead of Current Trade, Activity and History, with additional position
metrics inside Current Trade. Balance retains the approved breakdown and
transaction filters. Closed paper trade cards show the market, side, outcome,
identifier, percentage return, total cost and net proceeds separately from
realized P&L. The details include fees, book price, quantity, timestamps,
session and any available partial-fill and historical-chart information. The
screenshots use fixture trades. Published example values are not posted into
any account. Modes prevents switching into Real view through its selector
while the worker reports an active paper session or unresolved paper position.

The theme uses #0B0C12 background, #151221 surfaces, #00CFFF blue,
#A78BFA lavender, #D0C5E5 primary text, #B9B1CA secondary text, #A9A2BA muted
text, #303044 borders, #36EBA6 positive, #FF7692 negative and #777786
paused-task text. The controls retain the existing rounded proportions.

The ledger now includes separate reservation, fill and release audit events
in All. A reservation changes available cash without posting an expenditure.
Releases restore availability without creating a profit. A reserved execution
requires a stable ID. Partial exit IDs persist in the financial checkpoint
and duplicate inputs are rejected as no-ops, including after restart. The
baseline still submits simulated full exits only. The sync simulator still
creates no resting orders just to populate Pending. Deactivation safely
releases outstanding reservations where present and continues exit or settlement
management for held positions.

| View or state | Local fixture screenshot |
| --- | --- |
| Control and standby | [Control](iphone-screenshots/control.png) · [Typed dollar inputs](iphone-screenshots/control-decimal.png) |
| Control lifecycle | [Initialization](iphone-screenshots/control-initialization.png) · [Active](iphone-screenshots/control-active.png) |
| Markets | [Price, chart and contract](iphone-screenshots/markets.png) |
| Balance | [Portfolio and completed trades](iphone-screenshots/balance.png) · [Expanded trade](iphone-screenshots/balance-trade-details.png) |
| Balance filters | [Open](iphone-screenshots/balance-open.png) · [Pending](iphone-screenshots/balance-pending.png) · [Closed](iphone-screenshots/balance-closed.png) · [All](iphone-screenshots/balance-all.png) |
| Performance | [Collapsed](iphone-screenshots/performance.png) · [Open position](iphone-screenshots/performance-expanded.png) · [Persistent chart](iphone-screenshots/performance-chart.png) |
| Modes | [Demo selected](iphone-screenshots/modes.png) · [Real read-only fixture](iphone-screenshots/real-read-only-fixture.png) |
| Local Streamlit | [iPhone viewport emulation](iphone-screenshots/streamlit-iphone-emulation.png) |

[Previous interface screenshots](BALANCE_COMPLETION_REPORT.md#dashboard) show
the earlier order, theme and step controls.

## iPhone Home Screen installation after approval

The dashboard component supplies an XRP-Bot manifest, portrait standalone
settings, neon XRP icons in 180/192/512 pixels, Apple metadata, and safe-area
handling. On local same-origin Streamlit, Chromium verified the top-level
manifest and touch icon, and received the correct manifest MIME type. The
component also carries its own metadata when the parent is isolated.
There is no service worker. No private data or control request is made
available through an offline cache.

On iPhone, open the **deployed Streamlit dashboard's HTTPS address** directly
in Safari. Use **Share → Add to Home Screen**, leave **Open as Web App** enabled
when that option appears, set the name to **XRP-Bot** and tap **Add**. If the
action is hidden, scroll the Share sheet and use **Edit Actions**. Open the
new icon and check the navigation and cash banner. Sign in again from the
installed app if the owner session is separate. Keep the Home Screen icon
for updates delivered to the same HTTPS address.

HTTPS routing, installed launch behavior, icon handling and owner OAuth still
need a physical iPhone check on the hosted app. If Safari installs a bookmark
or omits the custom icon, use the same Home Screen shortcut and open it in
Safari for owner authentication as necessary. No additional host, native
wrapper, Apple developer membership or App Store submission is required.
[Streamlit static-file documentation](https://docs.streamlit.io/develop/concepts/configuration/serving-static-files)

## Standby and resource measurements

The existing Northflank process keeps its small HTTP control service reachable.
The paper engine blocks on an event when there is no active or scheduled
session and no open position. Paper-mode deployments no longer run the
separate continuous research/logging loop. The research-only entry point and
offline validation remain available. On activation the paper engine obtains
public training data on demand, uses a fresh training cache when available,
and waits for model fit before new entries. It does not reset the paired
window clock during initialization. Cold initialization can miss early windows.
On stopping, purchase fills are guarded again after any simulated delay.
The worker drops model and historical rows when they are no longer needed.
In-flight historical HTTP requests can finish or time out before background
collection fully cancels. Open positions remain managed independently of
the phone and browser.

Streamlit backs off repeat state reads during standby and requests public
Kalshi market data only for the visible Markets view. The browser's Binance
refresh is also scoped to Markets. With configured Kalshi read-only credentials,
the separate account synchronization still refreshes independently. Setting
the only Northflank replica to zero would also remove the activation endpoint
in this architecture. Standby is a reachable idle process, and any Northflank
billing reduction is unverified.

The following local measurements sample approximately 2.15 seconds per
state. They use actual worker threads, loopback dashboard responses and
temporary disk, with a mocked model, public market and settlement feed.
The Markets sample represents one visible-view fixture request outside
the worker. It does not measure production API traffic or transfer overhead.

| State | CPU | RSS | Loopback request bodies received | Market / settlement calls | Checkpoint writes | Storage growth |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Standby, dashboard closed | 0.04% | 36.32 MB | 0 / 0 B | 0 / 0 | 0 | 0 B |
| Standby, dashboard open | 0.71% | 36.43 MB | 2 / 3,020 B | 0 / 0 | 0 | 0 B |
| Standby, first history view | 0.59% | 37.67 MB | 1 / 136 B | 0 / 0 | 0 | 32,768 B SQLite initialization |
| Standby, Markets | 0.39% | 37.68 MB | 2 / 3,017 B | 0 / 0 from worker | 0 | 0 B |
| Active paper fixture | 0.89% | 37.86 MB | 2 / 3,060 B | 1 / 0 | 1 | 0 B |
| Stopping with open position | 0.75% | 37.87 MB | 2 / 4,591 B | 1 / 1 | 1 | 0 B |
| Standby after settlement | 1.09% | 37.88 MB | 2 / 4,736 B | 0 / 0 | 0 | 0 B during sampled standby |

Fixture activation took 10 ms, and settlement-to-standby took 3.72 s.
Two further fixture activation/stop cycles took 10/1,991 ms and 51/2,000 ms.
A separate real model fit on 5,760 synthetic rows took 8.63 s locally,
excluding data fetch. RSS was 45.83 MB after fitting and 40.67 MB after
dropping the model and training rows and collecting garbage. Process-level
RSS retains Python allocator and SQLite memory. The fixture does not
estimate hosted cold data collection time.

Polling for 100, 1,000, 9,000 and 30,000 closed-trade fixtures was
3,222, 3,229, 3,234 and 3,243 bytes respectively versus about 3.09 KB
before worker status fields. A completed 50-row page remained around
15.6 KB at 9,000 and 30,000 trades. Chart details remained on demand at
around 2.9 KB in the 55-point chart fixture. A populated active position
and chart add to a live poll.

## Verification and rollout

Python 3.11.18 passed all 115 discovery tests in 8.951 seconds, including
embedded JavaScript syntax. All 5 standalone ledger tests and Python
compilation passed. The accelerated 45-minute, 1-hour, 5-hour, 24-hour and
48-hour session summaries are byte-identical to the previously reported
fixture summaries. Eligible Every Market completed 3/3, 4/4, 20/20,
96/96 and 192/192. These are synthetic runs.

Local Chromium covered widths 320, 375, 390 and 430 CSS pixels. It checked the
five exact labels, one-line navigation, colors, lack of selection boxes,
cash on every view, decimal fields, transaction cards and the mode lock.
The previous history fixture still exercises authenticated history views,
chart retrieval, CSV downloads, reload and no automatic control action.
The WebKit executable was unavailable here. No physical device, actual
production login or hosted paper session was exercised.

Kalshi's official balance reference describes primary account defaults,
exchange-index aggregation and restricted API key scope. The current
integration makes no exchange-index or subaccount override. It displays
the reported portfolio value directly and does not add cash a second time.
The owner must compare the reported value and cash against the Predictions
account with matching key scope. The app keeps balance and history reads
owner-gated; Real credit, return history and unsupported reconstructed
cash values remain unavailable.
[Kalshi Balance API](https://docs.kalshi.com/api-reference/portfolio/get-balance)

1. After approval, choose the same reviewed revision for Northflank's existing
   one-replica worker and Streamlit's existing `app.py`. Review and integrate
   the prerequisite branch first if both hosts deploy from `main`.
2. On Northflank confirm the existing HTTPS route, `PAPER_PORT`,
   `PAPER_SERVICE_TOKEN`, and writable persistent `PAPER_STATE_PATH`.
   Review free space for the checkpoints, SQLite and the optional sibling
   `.training.json` cache. Reserve additional headroom for atomic rewrites
   and backups. Stop new entries and back up the state file, its
   `.comparison.json`, `.history.sqlite3`, and existing `.training.json`
   if present. Verify that the backups are readable. Keep existing financial data.
3. Deploy the reviewed worker build first. Keep `python worker.py` and its
   existing private Kalshi read-key settings if configured. Verify standby
   without an active persisted session and confirm the worker serves its
   authenticated endpoint. Old checkpoints migrate by supplying empty
   reservation journals and execution IDs when the fields are absent.
   The history index rebuilds from the checkpoints without fabricating prior events.
4. Deploy the same approved revision to Streamlit. Retain `PAPER_SERVICE_URL`
   and `PAPER_SERVICE_TOKEN`, and retain verified owner OAuth and
   `KALSHI_OWNER_EMAIL`. Run the [owner connection steps](BALANCE_COMPLETION_REPORT.md#owner-only-kalshi-verification-after-approval).
   Test all five views, then use the iPhone installation procedure above.
5. Start the approved 45-minute paired paper comparison at $5 per trade
   and $15 per account if sufficient virtual funds exist. It schedules three
   full XRP windows. Check initialization, close the dashboard while active,
   restart the worker once, and reopen. Reconcile positions, fees, money,
   chart history and skips. Verify session expiry blocks entries and the
   engine returns to standby after outstanding positions settle.

To roll back, stop entry, preserve current checkpoints and archive, and pin
both hosts to their previously matched revision. Verify ledger continuity
before reactivating. Older builds can drop newer reservation/ID fields if
they rewrite checkpoints, so keep a current recovery copy. Restore a prior
backup only after reconciling later activity. Keep Real locked throughout.

After the authorized hosted smoke, run at least 30 days of prospective paper
validation with frozen models/parameters and independent baseline, Every
Market, Selective and no-trade results. Evaluate net P&L after fees,
drawdown, calibration, participation, execution, skip reasons and worker
reliability/resource use. Extend the test if the evidence stays insufficient.
Synthetic results do not establish an edge.
