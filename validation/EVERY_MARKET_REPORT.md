# Every Market session validation

These are accelerated simulations using deterministic synthetic market snapshots,
predictions, books and settlements. They produced no forward paper-trading
results. The current experimental model does not have an independently
validated edge. The fixture P&L cannot establish which strategy is sustainably
profitable.

## Completed entries and exits

Each row uses the same observations for both strategies and a separate virtual
ledger for each. The two scenarios start with fresh virtual balances. The
eligible scenario provides an executable, qualifying standard or fallback
entry each window. The fault scenario injects market and data failures.

| Session | Windows | Eligible Every Market | Eligible Selective | Fault Every Market | Fault Selective | Trade cap / session cap per account |
|---|---:|---:|---:|---:|---:|---:|
| 45 min | 3 | 3 | 1 | 1 | 0 | $5 / $15 |
| 1 hour | 4 | 4 | 2 | 1 | 0 | $5 / $20 |
| 5 hours | 20 | 20 | 10 | 7 | 4 | $5 / $100 |
| 24 hours | 96 | 96 | 47 | 37 | 24 | $0.50 / $48 |
| 48 hours | 192 | 192 | 95 | 73 | 48 | $0.50 / $96 |

[Session totals](results/session-summary.csv) give spending, remaining budget,
participation, wins, losses and P&L by strategy and confidence tier.
[Trade audit](results/trades.csv) details all 665 trades, including the
predicted probability of the chosen side, executable price, total entry cost,
entry and exit fees, price at exit, net and both decision reasons. Monetary
amounts and expected returns in the CSVs are in cents. Observation times are
Unix seconds on the simulation clock. Positions exited at target (230),
through expiry protection (199) or at fixture settlement (236).

The harness checked the maximum affordable whole-contract size at the delayed
fill price and available depth for every entry, with the entry fee included.
It confirmed that the next contract would exceed the size cap or usable depth.
Cumulative spending stayed within both the configured cap and the number of
windows elapsed multiplied by the per-trade cap. Every Market spent $82.56 of
$96 in the 48-hour eligible scenario. The remaining $13.44 follows from
whole-contract sizing with fees. No catch-up spending was used.

All 203 fallback entries fell inside the 15–45 second window and selected the
highest modeled expected net among executable candidates at the time. In 19
entries both sides were executable. The decision uses modeled net after
estimated fees and considers contract price and affordable size along with
probability. It does not use later quotes or settlement information.

[Skip audit](results/skipped-markets.csv) lists all 595 account-window skips,
the injected condition, the final observation reason, and counts of every
reason across that window. Final reasons were 242 without a qualifying
standard signal, 80 missing predictions, 80 unobserved markets, 78 stale
snapshots, 76 out-of-bounds quotes/spreads, and 39 observations outside the
fallback window with no standard signal. For zero-depth cases, consult the
observation counts for failed fills at the signal limit. The final observation
can occur after the fallback window.

## Lifecycle and checks

Sessions ran through the paper service without a dashboard or reactivation.
Each scenario restarted in a fresh Python process with an open position.
The checkpoint restored the active session, countdown, spending, position and
history in both accounts. Signal telemetry resumed on the next poll. The
baseline balance and history stayed isolated. An additional observation after
each session expired produced no execution attempt or new entry. The
production worker-cycle test exercises headless operation separately. The
fixture uses five observations per window and injected delayed-book snapshots,
so it cannot validate hosted uptime, real network latency, venue fill
quality or model calibration.

Reproduce with Python 3.11 and the repository dependencies.

```sh
python -m unittest discover -s tests -v
python -m unittest -v test_demo_ledger
python -B -m validation.every_market_sessions /tmp/every-market-results
```

Test results on Python 3.11.18 were 92 passed in the complete discovery suite
and 5 passed in the standalone ledger suite. Python compilation and embedded
JavaScript syntax checks passed. Local mobile Chromium verified the exact
three-page navigation, Modes under Bot Control, the locked Real view and
the 48-hour budget controls.

## Deployment after approval

1. Review the Every Market PR and its prerequisite `paper-entry-timing`
   changes. Choose one approved Git revision for both services. If keeping the
   existing `main` deployment configuration, approve and integrate the
   prerequisite and Every Market changes first, then record the resulting
   `main` SHA in both deployment records.
2. In Northflank, open the existing worker service for `XRPNEGGA/XRP-Bot`.
   Keep one worker replica. Keep its HTTPS route to `PAPER_PORT` (8080 by
   default), its existing `PAPER_SERVICE_TOKEN`, and the bound
   `xrp-bot-data` volume. Find the current `PAPER_STATE_PATH` in Runtime
   variables. Before switching builds, back up that file and its sibling
   ending in `.comparison.json` if present. Keep both on the mounted volume.
3. In the worker's build settings, select the approved branch and build the
   recorded SHA. Open the build list and deploy that successful build to
   the worker service. Keep `python worker.py` as the start command
   (the repository Procfile provides it). Confirm the container starts and
   the HTTPS paper endpoint is reachable from Streamlit.
4. In Streamlit Community Cloud, open the existing app and confirm its repo
   is `XRPNEGGA/XRP-Bot`, its branch is the approved branch, and its entry
   point is `app.py`. In **Manage app → Settings → Secrets**, retain
   `PAPER_SERVICE_URL` set to the worker's HTTPS base URL and the matching
   `PAPER_SERVICE_TOKEN`. Retain existing sign-in secrets. If the app already
   tracks the approved branch, let it rebuild, then use **Manage app → Reboot**
   if needed. If the branch must change and Streamlit does not expose a branch
   editor, create a replacement app using **Create app → Deploy a public app
   from GitHub** (or the private repo option if applicable), supply that branch
   and `app.py`, and copy the existing secrets before deployment. If using
   configured OAuth on a new URL, register its `/oauth2callback` and update
   the redirect URI before testing sign-in.
5. On the approved dashboard confirm the three pages, select Demo and start a
   45-minute paper comparison with $5 per trade and a $15 session cap if both
   paper accounts have enough cash. Close the dashboard and reopen it after a
   window. Confirm the countdown advanced and examine the trade or skip audit.
   While the paper session is active, restart the Northflank worker once and
   verify the countdown, spending, history and any open position recover.
   Confirm Real remains locked. Track real elapsed forward results separately.
   If rollback is needed, restore both services to the prior matched revision
   and preserve the volume and checkpoint backups.
