# Balance and Current Trade completion

See the [history performance review](HISTORY_PERFORMANCE_REPORT.md) for
subsequent server-side pagination and 30-day chart retention.

## Dashboard

The existing cash banner remains above all five page sections. The banner and
Balance Cash field read the same selected account and honor the same visibility
toggle. The Balance headline is total equity, calculated for paper accounts as
ledger cash (including reserved amounts) plus the marked net liquidation
value. Open-position value never contributes to available cash. In Real
Mode both cash views show the authenticated cash field or an unavailable
state. The portfolio headline uses the separately reported Kalshi value
directly, with no addition of cash. Confirm its account scope against the
owner UI before relying on it as a reconciled total.

Market Comparison uses a two-pan outline scale. Active navigation uses
`#00CFFF`; inactive icons and labels use `#A78BFA`. The other four icon
paths are those in a0d0879. Feed updates preserve the active page and privacy
setting. All captures use synthetic fixture amounts or a mocked Real account.

| Page or state | Mobile fixture capture |
| --- | --- |
| Bot Control, scale inactive | [Bot Control](screenshots/bot-control.png) |
| Live Trading with an open position | [Open position](screenshots/live-trading-position.png) · [Watch chart](screenshots/watch-live-chart.png) |
| Market Comparison, scale active | [Market Comparison](screenshots/market-comparison.png) |
| Modes | [Modes](screenshots/modes.png) |
| Balance, Closed filter | [Closed](screenshots/balance-demo-closed.png) · [Expanded trade](screenshots/closed-expanded.png) |
| Other Balance filters | [Open](screenshots/balance-open.png) · [Pending](screenshots/balance-pending.png) · [All](screenshots/balance-all.png) |
| Account switching and privacy | [Mock Real](screenshots/balance-real-fixture.png) · [Hidden](screenshots/balance-hidden.png) |
| Available cash before, during and after a trade | [Before](screenshots/cash-before.png) · [During](screenshots/live-trading-position.png) · [After](screenshots/cash-after.png) |

## Chart and ledger

The worker checkpoints fresh bid/ask observations during each held paper
position. The chart accepts observations at least 10 seconds apart, retains
the first point and up to 95 later points per position, and keeps chart
data on the 24 most recent exit records per paper account. The record and
its entry and exit amounts outlive chart retention. Old checkpoints load
without chart data and do not backfill fabricated samples. Closed trades
with observations offer **View position chart**. A browser refresh may
return to Bot Control, but the worker's observations are available when
the chart is opened again. Raw YES model output is distinguished from a
calibrated probability. Calibrated uncertainty and regime are unavailable.

The ledger supports reserving fee-inclusive funds, debiting a reserved fill
and releasing the unfilled reserve. Reservations reduce available cash while
leaving cash equity and spending unchanged until a fill. The accounting
primitive for partial exits allocates each slice a proportional share of the
remaining cost and entry fees, rounding down in cents and assigning the
residual to the final slice. Exit fees apply to the corresponding proceeds.
A losing settlement credits zero and does not re-debit entry cost. Independent
tests cover these primitives. The baseline and paired executable strategies
still use synchronous entry and full-position exits; they create no resting
orders. The Pending filter will therefore normally be empty in Demo.

## Owner-only Kalshi verification after approval

1. On Northflank's existing worker, confirm that the private secret file is
   the production Kalshi RSA key and `KALSHI_READ_KEY_FILE` matches its mount.
   Set `KALSHI_READ_KEY_ID` to its matching production key ID. Use a read-only
   key if your account offers that scope. Keep both on the worker. The app uses
   a fixed allowlist of signed GET requests.
2. On Streamlit, open **Manage app → Settings → Secrets**. Confirm the existing
   HTTPS `PAPER_SERVICE_URL`, matching `PAPER_SERVICE_TOKEN`, owner email
   `KALSHI_OWNER_EMAIL`, and configured OAuth with verified email and the
   correct `/oauth2callback`. Never place the Kalshi private key in Streamlit
   or post either secret in a support message.
3. Open the app signed out. Select Real view and check that both cash views
   show unavailable and that portfolio records are absent. Repeat with a
   different signed-in email. The worker's direct portfolio route should
   return HTTP 401 without its bearer credential. Real controls stay locked.
4. Sign in with the verified owner email. In Modes choose **View real balance**,
   then compare the cash banner on all five pages to current cash in Kalshi's
   Predictions account. In Balance compare the separately reported Portfolio
   figure. Compare like scope (primary account, exchange indexes, and relevant
   subaccount) and timestamp. Then compare an existing open position, resting
   order, fill, settlement, deposit and withdrawal when the owner has examples.
   Do not create orders or move money to populate the comparison.
5. Visit each filter. Check oldest and newest returned records against Kalshi,
   and confirm incomplete-source notices appear when a source cannot be loaded.
   Switch to Demo and verify Real records disappear. Use the locked Real view
   only for this procedure.

Reviewed the official portfolio and historical GET docs for fixed-point
dollar strings, integer cents, cursor pagination, positions, fills,
settlements and funding history. These sources do not provide enough
complete timestamped account valuations and cash-flow records to calculate
reliable Real 24h trading performance or historical post-transaction cash.
Separate Real credit remains unavailable. The worker bearer route and
session-scoped owner gate were tested locally with mocks. Production
authentication and comparison to the owner's Kalshi account remain open.

## Scale and deployment

The Balance browser renders 50 transaction rows initially and can show more,
while exporting the full filtered list. This is UI pagination. A synthetic
benchmark of 9,000 closed positions across three ledgers (3,000 each)
produced a 6,746,236-byte state response at 188 ms median local generation and
serialization over seven runs. It excludes network transfer and browser parse
time. Server-side indexing and history paging are not implemented, and
full-history polling at that scale is unsuitable for routine mobile use.
For a growing long-lived deployment, request summaries on polling and page
indexed transaction rows and chart payloads separately.

After approval, follow the [Northflank and Streamlit deployment steps](EVERY_MARKET_REPORT.md#deployment-after-approval)
using matching approved revisions and one worker replica. Keep the existing
persistent volume, `PAPER_STATE_PATH`, comparison checkpoint and TLS route.
The earlier smoke checklist's three-page count is superseded by five.
Back up the state file and its `.comparison.json` sibling before switching.
Check both endpoints and five pages in the deployed environment.

To roll back, stop paper sessions and allow open positions to resolve if
possible, retain a copy of the current checkpoint and history, then pin
both services to the prior matched revisions. Verify restored ledgers
before reactivating. Some older revisions discard newer chart and reservation
fields when saving. Restore an older backup only after reconciling any trades
recorded since that backup. Keep Real locked throughout.

The first forward step after approval is a 45-minute matched paper smoke test
covering three XRP windows. Close the dashboard and restart the worker during
the session, then verify audit, cash, chart continuity and session expiry.
For evaluating the strategy, freeze parameters and collect at least 30 days of
forward paper observations or longer if evidence is insufficient. Keep separate
virtual accounts and a no-trade benchmark, and compare net P&L after fees,
fill quality and skip reasons. Synthetic simulation results do not establish
forward profitability.
