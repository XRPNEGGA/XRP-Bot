# Deferred paper-dashboard release

This branch combines `2c4e178` and `d9279f5` on top of `13e974b`.
The newer exchange chart, quote refresh, mobile scrolling, owner-password
gate, and session-slider behavior from main remain in place. The older
open functional-audit and Markets-preview pull requests were reviewed as
reference; their older frontend and authorization expectations were not
applied wholesale.

## Worker-first release

The existing Streamlit application follows `main/app.py`. Updating main
can release the frontend automatically. Before merging, deploy and verify
the reviewed matching worker build so the updated report endpoint and
spending-reset contract are available from the first frontend request.

1. Open the existing Northflank **xrp-bot-worker** service. Record the
   currently deployed build ID, existing command, mount, state path and
   worker port. Keep automatic deployment off during the rollout. Use
   the same one replica, compute plan, secrets, private route and
   existing `/data` mount. Leave the separate recorder service idle.
2. Check that no paper session or position is active. If needed, stop new
   entries and allow existing positions to resolve. Back up the paper
   checkpoint and its comparison, training, history and halt siblings
   to a new private directory on the existing volume. Check free space
   before copying. In the existing worker shell, with the paper engine
   idle, this copies only the paper checkpoint family and reports the
   directory name. Run it once.

   ```sh
   p="$PAPER_STATE_PATH"; case "$p" in /data/*) b=$(mktemp -d /data/paper-preupgrade.XXXXXX) && for f in "$p" "$p".*; do if [ -f "$f" ]; then cp -p -- "$f" "$b"/ || exit 1; fi; done; ls -l "$b";; *) echo "Check PAPER_STATE_PATH";; esac
   ```

   Check that the copy contains the expected checkpoint files. If copying
   an active SQLite history index is unavoidable, use SQLite's backup API
   for that index instead of copying its live main file by itself. Keep
   the recorder journal and `/data/xrp-recorder-backup.sqlite` in place.
3. Build the reviewed integration revision for the existing service and
   select it manually. Keep the existing Buildpack settings and choose
   **CMD Override → Custom command** with the launcher retained.

   ```sh
   python -u worker.py
   ```

   This is normal worker operation without the optional public recorder
   supervisor. Changing this command is a service restart and belongs in
   the maintenance window. Verify worker logs show the paper service in
   standby with the live lock in place and that no colocated recorder
   process is running. Check the existing checkpoint, account history,
   cash and the new authenticated paper report response.
4. After CI passes and the worker is confirmed, merge the verified PR.
   Preserve the existing Streamlit app record, URL, secrets, authentication,
   `app.py`, and the existing worker connection. Verify all five views
   on the existing URL after Streamlit updates.
5. With eligible markets available, use a controlled Demo session to
   verify readiness, timer, activation/deactivation, authentic quotes,
   persistence and the browser report download under Balance → Filter
   and sort. Stop new entries and allow any held paper position to
   resolve. Leave the engine in standby, with Real trading disabled.

If a frontend problem appears after updating main, revert the frontend
release through its tracked branch. Keep the current worker and durable
state when the API remains compatible. If the worker build must be rolled
back, preserve post-upgrade state and reconcile any paper activity before
restoring the prior checkpoint. The recorder should remain off during
normal worker operation. No hosted or real-money trading test is required.

## Compatibility notes

The current report and Real realized-return computation need the matching
worker. An older worker lacking the spending-reset capability cannot start
another timed baseline session when a nonzero amount has already been
spent, because some legacy worker revisions reset spending automatically.
The integrated UI fails closed in that case. A new explicit reset is
guarded by the last verified spent amount and requires a flat account.
Existing paper cash and confirmed history are preserved.

Reported Real cash and portfolio value are separate display fields. The
existing Kalshi position schema exposes exposure rather than a guaranteed
current valuation, so unavailable open-position value remains empty.
Net realized P&L uses verified current and historical Kalshi position
records, deducts reported trading fees once, and divides by reported
trading spend. It excludes transfers. Demo's 24-hour equity comparison is
separate. Missing data leaves performance unavailable.

The measured free-market research stays offline. The recorder database is
not a prerequisite. The retrospective findings and limits are in the
[free-data report](../intelligence/FREE_DATA_SESSION_REPORT.md).
