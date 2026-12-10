# Northflank shared-volume recorder pilot

This review branch adds an opt-in launcher. The existing Procfile still starts
`python worker.py`. This configuration belongs on the **existing worker
service** if approved. The separate `xrp-data-recorder` service can stay idle.
A Single Read/Write Northflank volume attaches to one pod. Putting both
processes in one container allows them to use separate files on that mount.

## Before any change to the worker

1. Record its currently deployed commit, build ID, runtime command, service
   settings, mount path and replica count. Confirm the currently deployed
   worker code matches the baseline this branch was prepared from
   (`2918e03`), or have the launcher applied to the exact approved revision.
   Do not replace an unrelated deployment with this branch. Leave CD off.
2. In the worker's Shell, check current storage without changing it. The
   following assumes the existing mount is `/persistent`.

   ```sh
   df -h /persistent
   du -sh /persistent
   awk '$5 == "/persistent" {print}' /proc/self/mountinfo
   ```

   Confirm that the path is a mounted writable volume and that the existing
   `PAPER_STATE_PATH` is on it. Check at least **1.5 GiB free** before a
   measurement window. Measure CPU, memory and available volume space during
   a representative existing paper session. The account's free capacity and
   current volume occupancy cannot be inferred from a nominal 6 GB allocation.
3. Preserve the current build for rollback, keep the existing worker token,
   port, private route, and state path, and follow the approved backup
   process. Use a maintenance window with no active paper positions or
   timed sessions for the initial launcher change.

## Settings after explicit approval

- Use the existing worker and its existing single replica, **0.2 vCPU / 512 MB**,
  current persistent volume, environment and health checks. Preserve the
  dashboard deployment and URL. There is no need to attach the volume to
  another service, add a port, or resize any resource.
- For a Buildpack worker, set repository root context `/`, Heroku stack
  `heroku/builder:24`, and review branch `pilot/colocated-recorder`. Select
  the new build manually after review. If the existing worker uses another
  build system, retain it and verify that it installs the branch's root
  requirements with Python 3.11 before selecting a build.
- Use **CMD Override → Custom command** retaining the Buildpack launcher.
  Substitute the already configured mount if it differs.

  ```sh
  python -u -m prospective.colocated --mount /persistent --poll-seconds 3
  ```

  The recorder starts at three-second sampling. Try `--poll-seconds 1` only
  after a representative paper session confirms headroom. Changing the command
  restarts the worker. Leave credentials on the existing worker as before.
  The recorder subprocess receives no account tokens or exchange keys.

## Behavior and verification

The supervisor launches the original `worker.py` and the public recorder
as separate processes. If the recorder exits, the worker continues and the
supervisor retries with a 30-second minimum interval between launch attempts.
If the worker exits, the supervisor terminates the recorder and exits with
failure so the platform can restart the workload. On normal shutdown both
children are terminated. The recorder reopens
`/persistent/xrp-public-recorder/events.sqlite`, with its SQLite WAL and
SQLite state. Restart gaps remain visible. The worker continues using
`PAPER_STATE_PATH` and its own checkpoint and history sibling files.
Both processes are independent of browser and phone connections.

The recorder runs at lower CPU priority, has a **192 MiB virtual address space
limit**, and stops when sampled free space reaches **1 GiB** or its database
and sidecar sizes reach **512 MiB**. These are one-second storage checks and
can overshoot between samples. They do not reserve filesystem blocks or
guarantee that the Northflank container cannot exhaust memory, CPU, I/O, or
shared upstream rate limits. A tripped storage guard leaves the worker
running and keeps recorded data for review.

After startup, verify the worker's existing health checks and authenticated
dashboard state, then run the read-only query twice a minute apart.

```sh
python -c 'import sqlite3; d=sqlite3.connect("file:/persistent/xrp-public-recorder/events.sqlite?mode=ro",uri=True); print(d.execute("SELECT kind,COUNT(*),MAX(receipt_ms) FROM events GROUP BY kind").fetchall())'
```

Check recent book and XRP receipts, worker latency, CPU throttling, resident
memory, 429 responses and disk headroom. Close the dashboard and verify new
journal rows afterward. Check a controlled paper session for timing,
settlements and durable checkpoints before increasing recorder frequency.
If existing sessions slow down or feed errors rise, restore the old build
and command `python worker.py`. Leave all volume contents in place.

## Other free options

- A separate already-available always-on Linux host can keep a local SQLite
  journal and does not contend with the paper worker. Verify uptime and API
  connectivity from its region.
- GitHub-hosted runners can perform bounded measurements, but job limits and
  ephemeral disks prevent one continuous 24-hour run on a durable journal.
  Earlier segmented jobs used independent disks and stopped after a failure.
- Free object storage can hold periodic consistent SQLite backups or immutable
  exports, subject to quotas and permitted data retention. An object bucket
  is unsuitable as the live SQLite WAL filesystem. An ephemeral container
  plus periodic backups leaves a recovery gap.

## Local evidence

Python 3.11.18, local cgroup CPU quota 0.2 vCPU, memory limit 8 GiB.
The actual worker was in standby with no dashboard connection. The temporary
test directory stood in for the mounted production volume. Mount admission
and the storage guard were checked separately in unit tests.

- Three-second run, 16.09 seconds including startup and shutdown. Six books,
  1,000 Kalshi trades and 22 XRP trades. Worker peak RSS 34.5 MB and
  recorder peak RSS 39.2 MB. Combined child CPU time sampled was 1.55 seconds
  (about 0.10 vCPU on the wall interval), including initial trade backfill.
- The one-second run on the same journal ended at 20 books, 1,400 Kalshi
  trades and 30 XRP trades combined. It killed and restarted the recorder
  child while the worker remained running. The journal was 847,872 bytes
  after shutdown, including initial trade backfill.
- With a separate live recorder sampling at one second, the local simulated
  paper lifecycle completed activation, stop with a pending settlement, and
  return to standby. The live recorder captured 20 books, 400 Kalshi trades
  and 13 XRP trades during that check. The fixture supplies market inputs
  and omits real history training and hosted network latency.

These runs do not measure production memory peaks, long-run storage growth,
one-second completeness, or contention during real training. The disk cap
can end recording before 24 hours. The proposed 30-day trial needs measured
growth plus space for the existing paper database, SQLite sidecars and
a recovery buffer.
