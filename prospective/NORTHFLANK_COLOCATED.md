# Shared-volume recorder for worker revision 13bef0f

Use `pilot/colocated-main-13bef0f` for this Northflank worker after approval.
The older pilot at `aac5c6d` uses a different paper engine, worker, ledger
and persistence implementation. Its rollback compatibility with main
`13bef0f` is unverified. This branch starts at the exact deployed commit
and adds only the recorder, its supervisor, Python build configuration,
and tests. The worker, paper service, state writer and reader, dashboard,
trading logic, and default Procfile are identical to `13bef0f`.

## Preflight

1. Record the existing deployment build ID, settings and effective startup
   command. Keep continuous deployment off. Pick a maintenance window
   since changing the build or launcher restarts the worker.
2. Keep the existing volume mounted at `/data`. The reported **5.9 GiB
   free** clears the pilot's preliminary **1.5 GiB** free-space check.
   Keep the existing value of `PAPER_STATE_PATH`. Confirm the existing
   checkpoint, if present, is writable and belongs beneath this mount.
   Run these read-only checks in the current worker's Shell.

   ```sh
   df -h /data
   awk '$5 == "/data" {print; mounted=1} END {exit !mounted}' /proc/self/mountinfo
   python -c 'import os; from pathlib import Path; p=Path(os.environ["PAPER_STATE_PATH"]).resolve(); assert p.is_relative_to(Path("/data")); print(p, "exists:", p.is_file())'
   ```

3. Follow the existing backup process before rollout. Do not relocate or
   initialize paper files. Keep the existing service token, port, routes,
   health checks, single replica, 0.2 vCPU and 512 MB.

## Settings after approval

Use the existing worker service and build workflow. For Buildpack, use
repository root `/` and stack `heroku/builder:24`. The added
`.python-version` asks for Python 3.11 and requirements add the recorder's
WebSocket dependency. Confirm Python 3.11.x and dependency installation
in the build log. For a different build system verify that it installs the
updated requirements. Select the new build manually and set **CMD Override
→ Custom command** (retaining the Buildpack launcher if applicable).

```sh
python -u -m prospective.colocated --mount /data --poll-seconds 3
```

The supervisor starts the original worker and a separate public-feed
recorder at `/data/xrp-public-recorder/events.sqlite`. SQLite WAL and
sidecar files stay in that subdirectory. Main's paper checkpoint is JSON
at `PAPER_STATE_PATH`, with no schema migration on this branch. The
recorder receives no paper service token or exchange keys. The recorder
stops at a sampled **1 GiB free-space reserve** or **512 MiB journal and
sidecar total**. A recorder failure does not take down the worker. These
limits do not establish hosted capacity during historical collection.
Unlike the older pilot's worker, main starts historical research at launch.

## Verify and roll back

Check the existing private worker health and dashboard controls first.
Run the query twice a minute apart and verify fresh `book`, `trade` and
`xrp` rows. After a controlled restart, verify the same journal retains
earlier rows and continues recording.

```sh
python -c 'import sqlite3; d=sqlite3.connect("file:/data/xrp-public-recorder/events.sqlite?mode=ro",uri=True); print(d.execute("SELECT kind,COUNT(*),MAX(receipt_ms) FROM events GROUP BY kind").fetchall())'
```

For rollback, select the saved **13bef0f** build and restore its original
runtime command, normally `python worker.py` or its unchanged Procfile
default. Keep the same `/data` attachment and `PAPER_STATE_PATH`.
Leave recorder files in place. The old worker ignores the recorder
directory and reads the current checkpoint in the same format, including
any legitimate paper activity since the change. A routine rollback does
not require restoring older data. Confirm the existing private health
check and paper state after restart.

Local fixture verification covered byte-for-byte checkpoint preservation
during recording, reopen with the original paper reader, and SQLite
journal deduplication after reopen. Hosted performance and available
space throughout the 24-hour window remain unverified.
