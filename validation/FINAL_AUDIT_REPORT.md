# Final independent audit corrections

Application baseline for this audit is `742e729` on `paper/every-market`.
The experimental research branch is unchanged. No merge, deployment,
account authentication, hosted trading, or spending-limit increase occurred.

## Corrections

- New paper sessions accept **45 to 2,880 minutes in 15-minute
  increments**. Shared worker validation applies to direct timed baseline
  and comparison authorization. The legacy HTTP activation alias also
  uses the timed path, with 60 minutes if the duration field is omitted.
  Supplied invalid durations, including 15 and 30, are rejected. The
  current dashboard uses the same bounds and displays the existing
  fee-inclusive paired coverage check. Existing authorized checkpoints
  and historical transactions are preserved.
- Each new timed authorization has a persisted UUID independent of a
  provisional, scheduled, or actual opening. New baseline and paired
  positions inherit their authorization ID. Both paired accounts share
  the session identity and keep separate ledgers. Starting a new baseline
  authorization does not reset cumulative spending. Reservation, fill
  and release attribution follows the original reservation. The audit
  also found that a reserved debit could take the next trade's projected
  history record. Reserved debits now resolve through their own ledger
  event index before normal trade attribution. Older records keep their
  existing IDs, including records with no original session attribution.
- Entry execution checks the stop flag, session deadline and snapshot
  freshness both before a simulated fill and after its delay. Held
  positions can still be sold or settled after authorization is canceled,
  expired or failed. The market-open verification, Ready deadline and
  actual expiry from the existing countdown remain in place.
- A recoverable request error marks the connection interrupted and
  preserves the authorization. An unexpected exception latches all three
  paper accounts against new entries. The worker persists a halt marker
  before writing both checkpoints and removes it only after both writes
  succeed. If interrupted, startup sees the marker and finishes applying
  the halt. Failed sessions do not reactivate themselves. If the volume
  cannot persist the marker or checkpoints, the process blocks entries
  in memory and retries. Durability across restart requires the volume
  to accept at least the halt marker or the affected checkpoint writes.

Only the duration validation message and minimum changed in the interface.
The five-page layout, themes, countdown and Markets chart remain intact.
The owner-only authenticated Kalshi account integration remains read-only.
The worker rejects Real requests at the paper control boundary and has
no production order-submission path. The $5 fee-inclusive cap and
one-trade-per-activation rule are requirements for any future authorized
Real executor. The current locked application has no Real execution to
test against those limits. Paper defaults remain $5 trade and session
limit, and the existing paper ceiling remains $100. No credentials were
requested, copied into logs or used in a production authentication test.

## Verification

Python 3.11.18 passed **132 application tests** in **9.916 seconds**.
The unchanged research branch passed its **9 protocol tests** and the
standalone ledger passed **5 tests**. Python compilation, embedded
JavaScript syntax, and the Chromium mobile regression at **320, 375,
390 and 430 CSS pixels** passed. WebKit was unavailable. Coverage includes
HTTP bounds, all valid duration increments, delayed openings, reserved-fill
attribution, interrupted checkpoint writes, fatal and recoverable failures,
session expiry during a delayed fill, budget carryover, market freshness,
Chart subscription cleanup and owner-only access. Cache tests verify
the 60-day lookback, six-hour refresh schedule and activity-driven
training. No new profitability research ran.

The previous 45-minute, 1-hour, 5-hour, 24-hour and 48-hour outcome rows
matched byte-for-byte after removing the additional 12-hour rows.
Eligible Every Market fixture completions, in duration order, were
**3/3, 4/4, 20/20, 48/48, 96/96 and 192/192**. The 12-hour fixture
used a $2 fee-inclusive trade cap and $96 session cap, and spent $90.48
in eligible Every Market. The 12-hour fault fixture completed 19/48.
These are accelerated synthetic scenarios and do not establish hosted
workability, actual fills, or forward profitability.

## Review and deployment after separate approval

1. Record the approved source SHA and preserve one authoritative
   Northflank worker. Stop new paper entries and allow open positions to
   resolve where practical. Take a dated snapshot of the existing
   persistent volume. Verify that `PAPER_STATE_PATH` and its
   `.comparison.json`, `.history.sqlite3`, `.training.json`, and
   `.paper-halt.json` siblings are readable if present. Never discard
   a halt marker during backup, migration, or recovery.
2. On Northflank keep the existing worker's GitHub source, one replica,
   volume mount, and `python worker.py` startup command. Confirm
   `PAPER_STATE_PATH` is writable on the mount. Keep `PAPER_PORT`
   (8080 by default), the private `PAPER_SERVICE_TOKEN`, and the
   existing worker HTTPS route. Retain the existing optional production
   read-only key variables on the worker if configured. Deploy only the
   approved successful build and verify standby and the private API.
3. On Streamlit deploy the matching approved source with `app.py`.
   Retain `PAPER_SERVICE_URL` pointing to the worker's HTTPS base URL,
   the matching `PAPER_SERVICE_TOKEN`, and the existing OAuth
   configuration and verified `KALSHI_OWNER_EMAIL`. Verify the
   signed-out and non-owner views before checking the owner connection.
   [Owner account procedure](BALANCE_COMPLETION_REPORT.md#owner-only-kalshi-verification-after-approval)
4. On a physical iPhone open the hosted HTTPS URL in Safari and check
   Control, Markets, Balance, Performance and Modes. Confirm all five
   labels, the available-cash banner, persisted page selection, and
   owner isolation. In Markets verify a genuine XRP price, stale and
   reconnect states, and that leaving the page ends the subscription
   without activating the engine. Use **Share → Add to Home Screen**,
   enable **Open as Web App** if offered, launch from the icon and
   confirm the navigation, safe area and owner sign-in.
5. Run one controlled **45-minute paper comparison** after verifying
   that both independent comparison accounts have at least $15. Select
   $5 per trade and a $15 cap in the comparison controls. Set 45 minutes
   and explicitly start the comparison. Verify Initializing, Ready and
   three full scheduled market windows once the clock starts. Close
   the dashboard, restart the worker once, and reopen. Verify the
   authorization ID and end timestamp remain unchanged, spending and
   eligible skips reconcile, expiration blocks new entry, and an
   unresolved position is managed until safe exit or settlement.
   Execution safeguards can legitimately skip a market.

For rollback, stop authorization, let held positions resolve if
practical, and take another dated backup before pinning both worker
and Streamlit to the prior matching SHA. Do not roll a pending or failed
authorization back into older code. If a halt marker is present, first
recover using the audited revision and verify both checkpoints are
disabled. Reconcile any post-backup paper activity before using an
older checkpoint. Keep Real locked throughout.

Production credentials, mounted-volume durability, the physical iPhone
check and the real-elapsed 45-minute smoke remain unverified. After
approval and successful hosted smoke testing, use the existing frozen,
minimum 30-day prospective paper protocol. [Prospective research plan](https://github.com/XRPNEGGA/XRP-Bot/blob/7b3775a/intelligence/REPORT.md)
