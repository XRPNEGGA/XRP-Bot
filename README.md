# XRP 15-Minute Kalshi Research Bot

This repository runs a research worker and Streamlit dashboard. The worker can also run an optional paper account. It does not submit exchange orders.

## Current worker behavior

- Polls the live XRP/Kalshi market snapshot every 30 seconds.
- Rebuilds up to 60 days of resolved `KXXRP15M` market observations in memory at startup.
- Refreshes the most recent day every six hours and keeps the rolling 60-day cache in memory.
- Rebuilds the historical cache after a process restart; it does not require a GitHub token or CSV archive.
- Retries temporary HTTP 429 and 5xx responses with bounded backoff.

## Paper trading

Bot Control activates and deactivates the paper worker. Live Trading shows the
chart, paper P&L, positions and history. **Watch live** opens an in-app,
read-only chart of observed Kalshi bid and ask quotes for the open paper position.
Market Comparison shows Binance XRP/USDT and Kalshi quotes. Modes displays paper
mode and the locked real-money mode.

The worker evaluates entries while the contract is open after a usable closed
minute candle is available. Quotes and feature data must be fresh and the existing
edge, spread, price and fee-inclusive budget checks still apply. Existing exit
rules apply even to late entries, so expiry protection can close a position soon
after entry. Paper execution waits one second after a signal, then checks a fresh public
Kalshi order book before simulating a fill at the same or better price. It uses
at most half of the displayed size at the best level. Entries can partially fill.
Exits require enough depth for the entire position, or remain open for later
evaluation or official settlement. Closed positions use the same estimated
fees and persistent paper ledger. This approximates fills without exchange
queue position or liquidity guarantees.

Paper trade and session budgets default to $5 and can be configured up to $100.
Trade Again reactivates a stopped bot with its cumulative spending, cash and
history intact. To reset spending, stop the bot, wait for any open position to
close, and confirm **Start New Paper Session**. A reset preserves cash, history
and duplicate-entry protection. Real-money mode remains disabled. When enabled, the fee-inclusive trade
amount and cumulative session limit will come from the settings in Bot Control.

## Historical feature timing

Each resolved contract produces pre-expiry observations at closed one-minute
boundaries, plus fixed 180-second and 60-second reference observations where
available:

- Binance XRPUSDT 1-minute candles are aggregated through each evaluation timestamp.
- Kalshi 1-minute candles are selected only when their end timestamp is at or before that same feature cutoff.
- Kalshi batch requests are sized using the shared time range multiplied by ticker count, staying below the documented 10,000-candle response cap; a failed batch is logged without discarding Binance-only observations.
- Kalshi's supported candle intervals are 1, 60, and 1440 minutes; daily bars are not used as a proxy for a 15-minute contract.
- Rows with insufficient Binance minute-candle coverage are excluded.
- Rows record feature timestamps, candle coverage, candle age, contract strike metadata, and the resolved outcome.

## Chronological research backtest

After each successful historical refresh, `worker.py` runs `backtest.py` against the in-memory observations and logs `HISTORICAL BACKTEST REPORT`.

- Rows are sorted by feature timestamp and split chronologically: oldest 70% for fitting, next 15% for validation reporting, newest 15% as the untouched test period.
- A small, standard-library logistic regression uses pre-expiry XRP movement/range/volume and the available Kalshi YES quote features.
- The report compares model probabilities with a Kalshi YES midpoint baseline using Brier score, log loss, accuracy, ROC AUC, and a 10-bin calibration error.
- Missing feature values are imputed and scaled using training-period statistics only.
- The test period is not used for feature selection, tuning, or threshold selection.
- This is a probability-scoring experiment only: no trade simulation, order submission, or profit claim is made.

A lower Brier score or log loss is better. Accuracy alone is not enough to establish a useful probability model. Compare the model with the market midpoint on the same test rows and inspect calibration before drawing conclusions.

The Binance XRPUSDT feed is a **proxy**, not the CF Benchmarks XRPUSD RTI settlement source used by Kalshi. Kalshi's XRP 15-minute rules compare the CF Benchmarks index averages at the start and end of the contract; Binance spot candles do not reproduce that exact reference. Therefore the backtest is provisional research, not proof of a tradable edge. A separate aligned CF Benchmarks reference dataset and fee/slippage analysis are still required.

## Safety status

The worker and backtest report continue to set:

- `probability_model_validated: false`
- `live_trading_enabled: false`
- `trade_simulation_enabled: false`

These flags must remain false until the settlement-reference mismatch is addressed, out-of-sample results are independently reviewed, fee/slippage analysis is complete, and execution/risk controls are separately verified. Dashboard trade-size inputs are not connected to order execution.

## Run tests

The suite uses Python 3.11 in GitHub Actions. Install `requests` in the test environment and make Node.js available on `PATH` for the dashboard checks:

```bash
python -m pip install requests
python -m unittest discover -s tests -v
```

## Deploying

The Northflank worker service uses `python worker.py`. This repository does not currently trigger automatic Northflank deployments; rebuild/redeploy the worker after updating the `main` branch.

To connect the paper account, configure a private Northflank worker environment
variable named `PAPER_SERVICE_TOKEN` with a secret of at least 32 characters.
Set `PAPER_STATE_PATH` to a writable JSON file on a persistent volume. Route the
worker's `PAPER_PORT` (default 8080) through a Northflank HTTPS endpoint reachable
from the Streamlit server. In Streamlit secrets, set `PAPER_SERVICE_URL` to that
HTTPS base URL and `PAPER_SERVICE_TOKEN` to the same secret. Deploy the worker
and dashboard from the same reviewed revision so the dashboard can render the
worker's paper P&L fields. Paper balances and P&L are simulated, and unrealized
P&L uses a fresh position bid and an estimated closing fee.


### Backtest diagnostics and temporal-integrity checks

The historical worker emits separate `HISTORICAL BACKTEST SUMMARY`,
`HISTORICAL BACKTEST VALIDATION`, and `HISTORICAL BACKTEST TEST` log
entries so the later-period metrics can be found without copying one long JSON
line. Metrics include predicted YES rate, probability range, and the
50%-threshold confusion matrix to help investigate unexpectedly high accuracy.

The collector records the timestamp of the final Binance candle included in
each feature window. Before fitting, the backtest audits both Binance and
Kalshi candle timestamps against the feature timestamp and checks that the
feature timestamp falls inside the contract window. Rows with future-dated
feature candles are excluded. If any temporal-integrity violation is detected,
the report marks `results_research_usable` false and will not mark the model
as beating the Kalshi midpoint baseline. These checks do not validate the
Binance proxy against CF Benchmarks XRPUSD_RTI, and they do not enable trading.


### Entry-timing replay

The worker also logs `HISTORICAL ENTRY TIMING`. It compares first qualifying
variable-time entry with the fixed 180-second and fixed 60-second references on
the same later contracts. All three use the same XRP model and existing policy.
The model still trains on 180-second reference features, using only outcomes
recorded before the first replay market opens. Research does not promote or
tune the active strategy.

The replay evaluates one-minute closing quotes, uses the existing simulated fee
and exit rules, and applies an independent $5 budget per contract. Reported
paper results depend on the quoted-price simulation and omit market depth,
intraminute execution and session-wide capital limits. The existing
XRP-only, Kalshi-only, combined and midpoint comparison is reported at the
180-second reference cutoff.

### Optional Kalshi account connection

Public XRP market data and paper trading work without Kalshi credentials.
To verify authenticated account access, configure a dedicated key for the
production Kalshi API. Choose read-only permissions if the account offers that
option. Add the key only to the **Northflank worker's** private secret settings.

1. Mount the RSA private key as a private secret file, for example
   `/secrets/kalshi-read.pem`.
2. Set the worker variable `KALSHI_READ_KEY_FILE` to that path and
   `KALSHI_READ_KEY_ID` to the corresponding Kalshi key ID.
3. After a reviewed deployment, open **Modes** and check for **Kalshi read-only
   access verified**. The check runs once a minute when configured and the paper
   service is enabled. Leave both settings unset to disable it.

The worker signs only a fixed `GET /trade-api/v2/portfolio/balance` check.
The paper state includes connection status only. A separate authenticated worker
endpoint returns fresh cash in cents to the Streamlit server. The dashboard
passes the balance to the browser only for a signed-in, verified owner. Keys
and signatures stay on the worker. Real Mode stays locked for trades.

#### Show the balance to the owner

1. In Google Cloud Console, configure an OAuth consent screen and create an
   OAuth client of type **Web application**. If the app is in testing, add your
   Google account as a test user.
2. Add your deployed Streamlit URL plus `/oauth2callback` as the OAuth client's
   authorized redirect URI. Use the same HTTPS URL in Streamlit secrets.
3. Keep the existing `PAPER_SERVICE_URL` and `PAPER_SERVICE_TOKEN` in Streamlit
   secrets. Add the owner allowlist and OIDC settings below. Generate a strong
   random cookie secret. Save these in the app's private secrets settings.

```toml
KALSHI_OWNER_EMAIL = "you@example.com"

[auth]
redirect_uri = "https://YOUR-STREAMLIT-HOST/oauth2callback"
cookie_secret = "REPLACE-WITH-A-RANDOM-SECRET"
client_id = "YOUR-GOOGLE-OAUTH-CLIENT-ID"
client_secret = "YOUR-GOOGLE-OAUTH-CLIENT-SECRET"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
```

4. Deploy the dashboard and the worker from the same reviewed revision. On the
   dashboard choose **Sign in to see your Kalshi balance**, then **Modes →
   View real balance**. The cash card switches to live Kalshi cash. Choose
   **View demo** to see virtual cash and return to paper controls.

Only the Google account with a verified email matching `KALSHI_OWNER_EMAIL`
can see the live balance. It is unavailable if the worker check fails or
expires. Viewing the real balance does not submit any order, stop an already
running paper session, or enable real-money execution.

### Every Market paper comparison

In **Bot Control**, set trade amount and session limit, choose a duration in
15-minute increments up to 48 hours, then confirm **Start paper comparison**. The trial starts
at the next full XRP window. The preview shows the total scheduled windows and
the budget required at the configured per-trade amount. Comparison-only
amount inputs accept cents, and inherit the Bot Control values when left blank. The worker rejects
plans exceeding either account's virtual cash, the session limit, or the
existing $100 paper ceiling.

This runs Every Market and Selective in two persistent paper accounts alongside
the existing standalone paper account. They use the same market snapshot,
probability calculation and available fill book when both request a simulation
for the same contract. Each can open at most one position per window. Each uses
its own cash and cumulative fee-inclusive spending. An explicit new comparison
refreshes only its spending counters; cash, trades, and duplicate protection
are retained. The paired checkpoint is beside `PAPER_STATE_PATH` with the
suffix `.comparison.json`.

Both use the current experimental XRP model and the same quote and liquidity
checks. On each eligible side, the comparison sizes from the delayed executable
price, estimated entry fee, per-trade cap and usable displayed depth. Every Market also considers the highest modeled net-expectation
candidate 15–45 seconds before close when the standard signal does not qualify.
Those trades are marked lower-confidence and their net P&L is tracked
separately. Market/model disagreement is shown as a diagnostic, not a
calibrated uncertainty score. Missing data, insufficient liquidity or budget,
and unresolved positions can cause skipped markets. Stops and session expiry
block new entries while open positions remain under paper management until
exit or official settlement.

Read results in **Live Trading → Paper strategy comparison**. The dashboard
has five pages. **Modes** selects Demo or locked Real. **Balance** reflects the
selected mode and the primary paper strategy selected in Bot Control. Compare both
participation and net after fees across sessions. The existing estimator has
no independently validated edge, and a paired paper run alone does not prove
sustainable profitability. This comparison only uses the app's virtual
ledgers. It does not require Kalshi Demo cash, a transfer, or a new volume.

See the [Current Trade and Balance review](validation/BALANCE_LIVE_REPORT.md)
for accounting, synchronization and verification details.

See the [Balance completion report](validation/BALANCE_COMPLETION_REPORT.md)
for chart retention, mobile captures, and the owner-only Kalshi verification procedure.

See the [history performance and deployment review](validation/HISTORY_PERFORMANCE_REPORT.md)
for pagination, 30-day chart retention, measured payload sizes, and rollout checks.

The [iPhone and standby review](validation/IPHONE_STANDBY_REPORT.md) documents
the final interface, Home Screen setup, lifecycle measurements, and deployment checks.
