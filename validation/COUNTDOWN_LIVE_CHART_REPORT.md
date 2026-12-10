# Session countdown and live XRP chart

## Session timing

The Control status card displays a lifecycle dot, lavender clock and
tabular timer, a three-pixel remaining-duration bar, and the current
scheduled market. The countdown uses the worker's persisted timestamps.
It leaves the full duration displayed in Initializing and Ready. The
Control duration input is shared by the baseline Activate Bot button and
the separate paired Every Market/Selective session control. The card
prefers a live baseline countdown when both kinds run independently.

Activation writes the authorization, budget and duration to the existing
paper checkpoint before waking the engine. Paired authorization is written
to the existing comparison checkpoint. The worker waits for a fitted model
and a fresh eligible quote snapshot, then persists Ready and a UTC
15-minute boundary. It confirms that boundary with a fresh eligible
market snapshot in the first 15 seconds of the window. If the market
does not appear in that grace interval, it waits for a later complete
window within the Ready deadline. The persisted session starts at the
confirmed market's opening timestamp and ends exactly one authorized
duration later. Polling and data latency can still cost seconds of
observation. They do not change the authorized end once active.

Initialization and market-opening wait are each bounded to 20 minutes.
Timeout fails the authorization and returns the engine to standby if
there is no position to manage. Canceling Ready or Initializing disables
entry without placing a paper order. At active expiry or deactivation,
open positions continue under the existing position-management rules.
The scheduled market counter does not count trades or imply that a
skipped window was filled. Legacy stored active sessions retain their
existing state. The former baseline control request without a duration
remains compatible with old clients. The updated dashboard uses the
timed authorization for Activate Bot.

Restart tests covered initialization, Ready and active checkpoints.
A new worker must regain data and fit readiness before starting a
pending window. An already active window keeps its original end on
restart. The browser interpolates displayed seconds between backed
timestamps and shows unavailable after 12 seconds without a fresh
countdown update. It never controls the trading clock.

## XRP Markets chart

The view-only chart subscribes to Binance's public
`wss://data-stream.binance.vision/ws/xrpusdt@aggTrade` while Markets
is visible. It uses exchange trade time, browser receipt time and
aggregate trade ID. Out-of-order, duplicate, future-dated and overly
delayed observations cannot move the latest value. There is no synthetic
feed, startup backfill, disk writer or trading-worker wakeup. The plotted
window contains up to 60 seconds of received observations and at most
300 points. Looking at Markets does not alter the use of official
Kalshi settlement outcomes or any strategy.

The line and shaded area use genuine received trades. The tip slides
between rendered coordinates, and the numeric label and large price
are the same most recent observed trade. The halo runs only when the
stream is connected and fresh. On disconnection, the last genuine
price stays visible with stale/reconnecting status and update time.
Reconnect delay is bounded at 30 seconds. A disconnected view can
request a recent Binance aggregate trade by REST and labels that
transport separately. The one-minute change is derived from the two
latest complete Binance one-minute candles, excluding the open candle.
Leaving or hiding Markets closes its socket, timers, outstanding
requests and rendering callback. There are no chart playback controls.
[Binance public stream documentation](https://developers.binance.com/docs/binance-spot-api-docs/web-socket-streams)

One short workspace probe received a positive-price XRPUSDT aggregate
trade at exchange timestamp `1796919542291`. This confirms the public
endpoint and schema from the workspace. The emulated application tests
used mock WebSocket frames and REST candles for deterministic behavior.

## Local verification and resource observations

- Python 3.11.18 passed 121 discovery tests in 9.401 seconds and all five
  standalone ledger tests. Python compilation and JavaScript syntax
  passed. The 45-minute through 48-hour synthetic session summaries
  matched previous fixtures, including 192/192 eligible completions at
  48 hours.
- Chromium tested 320, 375, 390 and 430 CSS pixels, all five tabs, 48-hour
  timer width, readiness, freshness, latest price and completed candle
  change, stale indicator, reconnect, subscription cleanup and absence of
  automatic trading activation. The WebKit executable was unavailable.
- In a 2.15-second local fixture, closed-dashboard standby used about
  0.03% process CPU and 35.92 MB RSS, with zero market calls and zero
  checkpoint writes. The active fixture used 0.68% and 37.43 MB,
  with one mocked market read and one checkpoint write. Fixture
  activation dispatch took 10.1 ms and settlement-to-standby 3.71 s.
  These omit production data collection, fitting and market wait latency.
- The 9,000-trade empty-position fixture returned 3,276 bytes per worker
  poll, versus 3,234 bytes in the prior report. The 30,000-trade fixture
  returned 3,286 bytes. Timed-session metadata adds a small fixed-size
  payload. The 390px browser fixture used 4.38 MB total JS heap in the
  bounded burst test, and retained at most 300 price records. It closed
  its one connection when leaving Markets. Production bandwidth depends
  on incoming trade rate. No chart observations were written to storage.
  Only session transitions add durable clock fields in the existing
  paper checkpoints. Hosted CPU, RAM, traffic, cold training time
  and physical iPhone behavior remain unverified.

## Mobile fixture captures

[Standby](countdown-screenshots/control-standby.png) ·
[Initializing](countdown-screenshots/control-initializing.png) ·
[Ready](countdown-screenshots/control-ready.png) ·
[Active](countdown-screenshots/control-active.png) ·
[48 hours](countdown-screenshots/control-long.png) ·
[Stopping](countdown-screenshots/control-stopping.png)

[Markets live](countdown-screenshots/markets-live.png) ·
[Markets stale](countdown-screenshots/markets-stale.png) ·
[Animated chart fixture](countdown-screenshots/markets-fixture.gif) ·
[Balance](countdown-screenshots/balance.png) ·
[Performance](countdown-screenshots/performance.png) ·
[Modes](countdown-screenshots/modes.png)

The screenshots and nine-frame animation use simulated fixture values
in Chromium. They are design and lifecycle evidence.

## Deployment and rollback after approval

Use the [Northflank and Streamlit checklist](IPHONE_STANDBY_REPORT.md#verification-and-rollout).
Back up the baseline and comparison checkpoints, training cache and history
SQLite file. Stop paper entry and resolve open positions before switching if
practical. Deploy a matching reviewed revision on both hosts with one worker,
the existing volume, HTTPS route and private owner configuration. Maintain
the existing account gate and real-money lock.

Before a forward trial, check a typed 45-minute paper authorization through
Initializing, Ready and the first fresh complete market. Cancel once during
Ready in a separate dry check. During a real elapsed paper smoke session,
close the dashboard, restart the worker, reopen on an iPhone and verify
three scheduled windows, unchanged expiration, restored spending and safe
position management. Verify the public chart, stale state and Home Screen
installation from the deployed address. Verify Real remains owner-gated and
read-only separately. The prior minimum 30-day frozen prospective plan
remains the evidence requirement.

To roll back, stop entry and preserve current state, then pin both services
to the prior matching revision. Do not let an older build reopen a pending
authorization. Cancel Initializing/Ready sessions before rollback, reconcile
any active or unresolved position against the current checkpoint, and keep
the newer backup because older code does not understand the added window
fields. Resume paper trading only after verifying balances and settings.
