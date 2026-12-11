# Audit the live recorder without a deployment

The deployed `3cf2b38` tree contains the recorder, its SQLite journal, and
the colocation supervisor. It has no audit CLI. The journal class is for
writing and must not be used to inspect the original database. Python 3.11's
standard-library SQLite API provides the required read-only connection.

`a.py` is a standalone audit. It uses no packages, keys, account endpoints,
uploads, or live-trading code. It requires permission to read
`/data/xrp-public-recorder/events.sqlite` and its SQLite WAL sidecars.
It asks SQLite to open the original with `mode=ro` and uses one read
transaction for a consistent report. It does not use `immutable=1`, which
could ignore pending WAL data. Run it at idle priority. While the audit is
reading, SQLite can temporarily retain more WAL data if writes continue.

After transferring `a.py` to `/tmp/a.py`, run:

```sh
python /tmp/a.py
```

For exact scheduling comparison, optionally pass the actual known scheduled
start as `--start` with an ISO 8601 timezone offset. With no explicit start,
the journal's first recorder marker (or first observation) is used as a
reference, and its 24-hour end is nominal. The report still gives actual
first and last observed receipts. Use `--cadence 1` only if the deployed
recorder used the one-second setting. The default is three seconds.

The script prints the small summary and the path to a separate, private
`/tmp/xrp-audit-*.json` detail file. Under three-second sampling, a
complete window has a usable two-sided book within ten seconds of both
edges and no accepted book gap over ten seconds. The per-market cadence
buckets are empty slots, not a claim of lost orders. The API's REST
book has host request/receipt timestamps in this setup. The two bids
imply the opposite asks and preserve displayed sizes. The source stores
Binance XRP/USDT as an external spot proxy. An official benchmark stream
is separate and may be absent. Official settlement counts use finalized
Kalshi results. Late trade receipt can arise from intentional backfill.
The script cannot determine why recording last stopped from timestamps
alone. Use the Northflank **Logs** tab at the last receipt shown and check
for storage guard, process exits/restarts and provider errors. A file
modification time is not the observation window.

## Optional consistent copy

Run `python /tmp/a.py -b` to create the new
`/data/xrp-recorder-backup.sqlite` using SQLite's backup API and verify it
with `quick_check`. It includes committed WAL contents and refuses to
overwrite an existing file. The tool requires space for the copy with a
generous buffer above the supervisor's 1 GiB floor. This copy shares the
same volume until exported. For off-volume export, use Northflank's
authenticated file transfer from an authorized CLI or JavaScript client.
Use the same mechanism to retrieve the JSON report from its printed path.
Do not expose a public server or copy a live SQLite main file by itself.
[Northflank file transfer](https://northflank.com/docs/v1/api/copy-files)
