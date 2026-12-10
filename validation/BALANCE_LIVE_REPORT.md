# Current Trade and Balance review

This report describes the initial upgrade. See the [completion report](BALANCE_COMPLETION_REPORT.md) for subsequent changes.

## Root cause

In the reviewed branch, Current Trade previously used only the baseline
`position` and `position_bid` fields. Dashes correctly meant the baseline had
no open position, but appeared even with an open Every Market or Selective
position. There was no in-card explanation of current market analysis.
Streamlit polled every five seconds. The deployed worker revision, dashboard
cache and remote position state were not inspected.

The demo ledger already debited the purchase and entry fee and credited net
sale or settlement proceeds. The account summary previously showed cash only
and could not explain cost, realizations, or equity from a transaction view.
The position mark was a displayed bid with no supported depth check. The
existing real account bridge returned only the cash balance.

## Dashboard and accounting

Navigation is Bot Control, Live Trading, Market Comparison, Modes and Balance.
Modes moves the existing Demo and Real view buttons into a standalone fourth
page. Bot Control can choose the primary paper strategy shown on Balance.
This is a display preference. The worker continues managing all paper accounts
independently. The Balance layout uses the XRP-Bot dark theme, a wallet icon,
a visibility control, portfolio value and 24h change, three financial columns,
and the Open, Pending, Closed and All filters. The default filter is Closed.
Cards preserve expansion during updates. CSV exports use the displayed account
and filter, with a separate export for recorded demo valuations.

The worker projects each account's persisted debit and credit entries into
ordered records with stable account-local IDs and associates them with
position and trade metadata. Recent records carry entry and exit observation
times and session IDs where written. Legacy timestamps remain unavailable.
Entry fees reduce cash with the buy. Exit fees reduce gross sale proceeds.
A fee is exposed on its parent entry without a second cash posting. The
existing synchronous simulator supports partial entry fills and all-or-nothing
exits. There are no resting paper orders, virtual funding controls, reservation
events or partial exit events to report.

Portfolio equity is available cash plus estimated net liquidation value.
For active positions, the worker checks a recent public book using the same
half-depth allowance as the simulator. Where insufficient depth prevents a
full liquidation estimate, Positions and equity are unavailable. The chart
draws observed bids and asks and marks entry, target and any known actual
exit. Chart points are in-memory browser observations. It does not reconstruct
the pre-view or historical chart.

Five-minute demo equity samples persist beside each account ledger. 24h
performance uses a sample within five minutes at or before 24 hours ago.
There are no external cash flows for the current paper sim. Real 24h
performance is unavailable without suitable historical valuations and cash
flow reconciliation. Closed P&L is proceeds less exit fees and the inclusive
entry cost. A paper buy of $4.85 gross with a $0.15 fee takes available cash
from $100 to $95. A later $8.30 gross sale with a $0.10 fee credits $8.20,
giving $103.20 cash and +$3.20 P&L. A losing settlement credits $0, giving
$95 cash and −$5.00 P&L. These numbers illustrate the accounting.

## Kalshi read-only source

The worker signs only allowlisted production GET requests. It retrieves
`/portfolio/balance`, `/portfolio/positions`, `/portfolio/orders`,
`/portfolio/fills`, `/portfolio/settlements`, `/portfolio/deposits`,
`/portfolio/withdrawals`, and archive GETs for positions, fills and orders.
REST history depends on exchange availability and key access. Pagination
follows cursors and flags a failed or bounded source as incomplete. A refresh
allows up to 40 pages per endpoint and a 35-second history request budget.
Only allowlisted response fields reach the UI or exports. Portfolio value uses
the balance endpoint's reported value. Real liquidation marks, Credit,
balance after each event and 24h trading performance are unavailable. Live
and archived position records have different detail. Archived settlement
receipts cannot be reconstructed from the historical positions endpoint.

The worker keeps credentials private. The Streamlit backend requests the
private portfolio endpoint over HTTPS with the worker token for a verified,
matching owner email only. No write endpoint has been added. Real credential
and account retrieval were tested with fixtures only.

API reference: [balance](https://docs.kalshi.com/api-reference/portfolio/get-balance),
[positions](https://docs.kalshi.com/api-reference/portfolio/get-positions),
[orders](https://docs.kalshi.com/api-reference/orders/get-orders),
[fills](https://docs.kalshi.com/api-reference/portfolio/get-fills),
[settlements](https://docs.kalshi.com/api-reference/portfolio/get-settlements),
[deposits](https://docs.kalshi.com/api-reference/portfolio/get-deposits),
[withdrawals](https://docs.kalshi.com/api-reference/portfolio/get-withdrawals).

## Validation and rollout

The Python 3.11.18 discovery suite passed 98 tests, including the dashboard
JavaScript syntax check. The standalone ledger suite passed five tests.
Python compilation and the local mobile Chromium fixture checks passed.
The browser exercised all five screens, mode isolation, the comparison
position, transaction filters, card expansion and visibility. The accelerated
fixture harness completed its five durations in both scenarios and preserved
the Every Market eligible counts of 3, 4, 20, 96 and 192. These fixtures did
not use a deployed worker or real authenticated account.

The dashboard targets a two-second Streamlit fragment update. Actual cadence
depends on network and worker latency. Account history retrieval is cached on
the worker, with a 60-second pause between refreshes and a 15-second
owner-session UI cache. Public quote depth is throttled per active ticker.
The worker remains independent of the dashboard. Every Market and Selective
restore their session from the existing checkpoint. The baseline restores cash, history, open position and explicit
activation settings from the worker checkpoint. Older checkpoints without
activation settings still start inactive.

After approval, deploy matching worker and Streamlit revisions using the
[existing deployment instructions](EVERY_MARKET_REPORT.md#deployment-after-approval).
Keep the existing persistent paper state paths, one worker replica, TLS
route and private secrets. Retain `KALSHI_READ_KEY_ID`, `KALSHI_READ_KEY_FILE`
and verified owner configuration if previously configured. Smoke-test the
five pages, comparison recovery and owner-only visibility before a forward
run. No service was deployed for this review.

Remaining gaps include complete historical chart replay, explicit simulator
reservation and partial-exit events, a calibrated uncertainty/regime display,
server-side history indexing and real-account equity/credit verification
against a production account. Local accelerated results do not establish
predictive or trading performance.
