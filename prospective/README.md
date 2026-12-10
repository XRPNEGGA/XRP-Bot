# Prospective XRP paper-validation harness

This standalone recorder and shadow-account runner build on the XRP-Bot research branch. The dashboard, approved worker, account, session controls and deployment manifest remain in the application. The shadow candidates fit on development journal observations collected before the frozen evaluation window.

## Collection and restart behavior

Run one continuous recorder per journal on a local persistent POSIX filesystem. SQLite uses WAL and full synchronous transactions. The journal records the venue timestamp when supplied, local UTC receipt time, request start for depth snapshots, raw payload, and a venue event identifier when available. Requests with future source times are rejected. Clock regressions in the trial are counted and regressing books and price updates are excluded. Synchronize the host clock and track drift.

- Binance uses the public XRPUSDT aggregate-trade WebSocket. The recorder preserves price, quantity, venue time and trade-derived ID. Reconnects are logged. Prices cached for modeling are downsampled to one per second.
- Kalshi uses public REST for contract discovery, depth snapshots, trade pagination and settlement. Active contracts, cursors, trade IDs and settlement keys survive restarts. A resumed trade cursor does not provide depth during downtime. Both sides of the raw order book are retained. Implied asks use binary complements of opposing bids.
- Optional Kalshi streaming adds timestamped ticker and trade events using the supported authenticated market-data WebSocket. It is supplementary to the REST depth and recovery paths. It requires a key ID and a mounted RSA key file. The recorder signs only the WebSocket GET handshake. The authenticated feed has not been exercised against a live account.
- The Kalshi settlement snapshot records the official result, strike, and published benchmark expiration value when present. The recorder has no direct entitlement to CF Benchmarks. A licensed XRPUSD_RTI relay can supply JSON Lines with `symbol`, `value`, `source_id`, and ISO-8601 `source_time` through `--benchmark-stdin`. The recorder stores those values separately. Current comparison models use Binance as an external proxy feature. They do not substitute it for the official settlement outcome.
- Depth is sampled, not continuously reconstructed. Kalshi REST snapshots lack a proven exchange-time boundary, so the model excludes Binance observations received after the snapshot request and rejects round trips over 2.5 seconds. Disconnections, missed entire contracts during downtime, missing settlements, and market activity above fetch capacity can leave gaps. No historical depth is fabricated or filled forward.

The default three-second loop with one active contract typically requests discovery, depth and one trade page per cycle. Optional `--poll-seconds 1` prioritizes REST depth and moves routine discovery, trade and settlement calls to a ten-second auxiliary cadence. Market rollover still triggers immediate discovery. Burst loads, multiple active contracts, slow calls and 429s can reduce coverage. Measure cadence from the journal. Backfill adds at most one further trade page per pass and settlement processing is bounded. Kalshi calls share a configured minimum 0.5-second start interval, about two calls per second at most, and honor HTTP 429 Retry-After. These limits describe this client, not a venue quota guarantee. Verify the account tier, token costs, WebSocket connection policy and competing consumers before deployment. Binance uses one public stream with reconnect backoff and remains subject to the venue's ping, disconnect, and connection-rate policies. [Kalshi rate limits](https://docs.kalshi.com/getting_started/rate_limits) · [Kalshi WebSockets](https://docs.kalshi.com/getting_started/quick_start_websockets) · [Binance public WebSockets](https://developers.binance.com/docs/binance-spot-api-docs/web-socket-streams)

## Deployment prerequisites and cost envelope

Start with a single recorder and separate shadow process on one host with a local persistent volume. Do not put SQLite WAL on a shared network filesystem or add a second recorder replica against the same database. Keep trial and journal databases on separate paths from the baseline ledger. Use bounded disk monitoring, an NTP-synchronized clock, a supervisor, encrypted backups with SQLite's online backup API, and a verified restore procedure. Retain the complete prospective window and immutable manifest before rotating archives. Run these checks in a short pilot before committing to the full window. No hosted service or retention job is installed by this branch.

Size storage using measured committed database growth rather than raw message counts. A 30-second record-and-restart check produced an 802,816-byte journal. Extrapolating that short sample gives about 69 GB over 30 days, with considerable uncertainty from startup trade backfill and SQLite page allocation. Provision a short pilot first. An illustrative 30-day envelope is 100 GB plus backups, subject to measured p95 hourly growth, WAL and burst headroom. Plan availability for every XRP market window and monitor gaps and unlabelled markets.

A 730-hour month costs `730 × hourly compute price + provisioned GB × monthly volume price + backup, egress and licensing costs`. An illustrative $0.025/hour instance and 100 GB at $0.15/GB-month would cost $33.25/month before extras. This is an arithmetic example, not a Northflank quote or benchmark licensing estimate. Confirm actual regional prices, disk type, backup policy and benchmark entitlement with the owner before choosing a host.

## Freeze and run

Install the pinned research dependencies in a dedicated Python 3.11 environment. Start with the recorder only. The initial recordings are development data, while the dated window after the manifest is frozen is forward evaluation.

```sh
python3.11 -m venv /tmp/xrp-prospective
/tmp/xrp-prospective/bin/python -m pip install -r prospective/requirements.txt
/tmp/xrp-prospective/bin/python -m prospective.record /persistent/xrp-events.sqlite
```

For authenticated Kalshi market data, set `KALSHI_READ_KEY_ID` and `KALSHI_READ_KEY_FILE` through the host's secret settings, and add `--kalshi-stream`. Keep the mounted key and all recordings outside Git. A licensed relay can call `prospective.record JOURNAL --benchmark-stdin` separately. Use `--smoke-seconds` for a bounded connectivity check. Do not start an ongoing recorder before deployment approval.

After collecting mature data that covers all remaining-time intervals, use timezone-qualified ISO dates for the training cutoff and future trial start. Set shell variables `TRAINING_CUTOFF` and `FORWARD_START` before running the commands. Choose at least 30 days.

```sh
/tmp/xrp-prospective/bin/python -m prospective.paper freeze /persistent/xrp-events.sqlite /persistent/trial.json \
  --cutoff "$TRAINING_CUTOFF" --start "$FORWARD_START" --days 30
/tmp/xrp-prospective/bin/python -m prospective.paper init /persistent/xrp-events.sqlite \
  /persistent/trial.json /persistent/xrp-trial.sqlite
/tmp/xrp-prospective/bin/python -m prospective.paper follow /persistent/xrp-events.sqlite \
  /persistent/trial.json /persistent/xrp-trial.sqlite
/tmp/xrp-prospective/bin/python -m prospective.paper report /persistent/xrp-events.sqlite \
  /persistent/trial.json /persistent/xrp-trial.sqlite
```

The freeze command refuses insufficient data, requires at least 100 resolved contracts with paired features, both labels in the fit and calibration sets and every remaining-time bucket in each set, and refuses to overwrite a manifest. Fit and calibration sets are chronological and separated by contract availability. The manifest embeds coefficients, standardization and calibration constants, dates and execution parameters. Its SHA-256 is bound to the trial database; a changed manifest is rejected. The manifest also pins the exact shadow model, strategy and fee source files by SHA-256. Initialize before the start and record the digests in the review ticket. Use `follow --once` to consume the currently available journal without leaving anything running.

The forward trial freezes three shadow rules, using the Kalshi midpoint, time-dependent Kalshi-only estimates, and time-dependent Kalshi plus XRP estimates, plus a zero-spend no-trade control. All shadow accounts start with separate $100 virtual cash. Default trade and cumulative session limits are $5 inclusive of estimated fees, and the session can be explicitly configured up to $100. There are no automatic resets. If repeated sessions are intended, predeclare each reset with `--reset-at`. At the first processed event on or after that time, a flat account with no pending intent can reset spent only. Attempts are logged and never silently retried. Cash, history and duplicate-entry protection survive resets. A small unreset cap can yield too few fills to draw conclusions.

The runner has no access to the baseline service or ledger during execution. An optional `report --baseline-export PATH` reads a copy of a baseline JSON ledger and compares realized P&L, fees, and drawdown for the same observed contract-opening cohort. The baseline does not expose per-decision forecasts or fill delays in that export. Do not compare its calibration or fill quality using unavailable data.

## Execution and evaluation

The experimental rules check each usable book during the open window. They require a modeled 10¢ per contract settlement edge after estimated entry fees, a spread of at most 5¢, and a whole-cent executable touch. Orders are limits and may partially fill or fail. The shadow fill requires a later book whose request began at least one second after the intent and arrived before both expiry and the five-second wait cap. It prices at the new ask plus 1¢ and uses at most half of visible opposing depth. Fee-inclusive caps apply at fill time. Each account holds at most one position and buys each market at most once. These candidates hold to official settlement. The existing baseline exit policy continues independently. Depth snapshots cannot establish queue priority, intrapoll fills or an exchange fee schedule. The assumed quadratic estimated fee is the same as the existing paper simulator.

The report includes daily UTC fills, settlements, fees and realized net for each isolated account. It separates realized net and drawdown, fees, intents, fills, partial fills, missing fills, slippage and fill latency from accuracy, Brier score, log loss and calibration error. Prediction comparisons use the first usable observation per contract-minute, and paired scores compare the same samples across all three predictors. Remaining-time, midpoint-price and XRP regime splits are exploratory. The paired Brier delta is combined minus Kalshi-only, so negative values favor external XRP information. The report estimates a two-day block-bootstrap interval when at least ten paired dates are available. These intervals do not correct exploratory subgroup comparisons. The no-trade benchmark has zero P&L and no probability scores.

Elapsed calendar time does not establish sufficient market coverage or statistical evidence. At the end, verify observed versus expected markets, uptime, unresolved labels, comparable capital schedules, paired intervals, price-dependent error, fill assumptions and cost sensitivity. If evidence remains insufficient, register a follow-on window before it starts with the same frozen models and execution rules, and report both periods separately. Retraining creates a new challenger. Keep real-money execution disabled regardless of this trial's outcome.

## Daily operating check

Run the following against UTC quarter-hour boundaries, normally midnight to
midnight for completed days. Empty windows are reported even when nothing
reached the journal. An observed second reflects at least one valid observation
and should be compared with the configured cadence and requested coverage.
A gap in XRP observations can reflect low trading activity as well as a feed
interrupt. Track explicit restart/feed events alongside coverage.

```sh
/tmp/xrp-prospective/bin/python -m prospective.quality /persistent/xrp-events.sqlite "$UTC_FROM" "$UTC_TO"
```

Store the quality and paper reports daily, plus a read-only baseline snapshot.
Record process uptime, collector restarts, last committed event, missing
windows, official labels, delayed books, fee-inclusive net and disk growth.
Run the recorder and follower as supervised, long-lived background processes,
so closing a phone or dashboard does not control their lifecycle. Verify
that behavior once on the chosen host by closing the browser and confirming
continued journal commits, then restarting the worker and verifying that the
same volume and trial cursor are used. No hosted uptime or authenticated depth
stream has been established for this revision.
