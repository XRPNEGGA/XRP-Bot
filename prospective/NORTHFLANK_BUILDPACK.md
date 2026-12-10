# Northflank Buildpack configuration for xrp-data-recorder

This recorder-only build branch is based on `research/evidence-data-audit`
at `2918e03`. Its root requirements and Procfile are specific to the recorder
image. Select this branch only on the recorder service.

## Settings to save before deployment

1. Open the separate `xrp-data-recorder` service. Keep continuous deployment
   (CD) off before changing the source or saving settings.
2. Under build options select `XRPNEGGA/XRP-Bot`, branch
   `pilot/northflank-recorder-buildpack`, **Buildpack**, root context `/`,
   and the **heroku/builder:24** stack. Leave custom buildpacks empty.
   The root `.python-version` requests the latest supported Python 3.11 patch.
   The root `requirements.txt` includes `prospective/requirements.txt`.
3. Under **CMD Override**, select **Custom command** (the mode that retains
   the Buildpack launcher). Enter the following command.
   The option starts with two ASCII hyphens.

   ```sh
   python -u -m prospective.record /persistent/xrp-events.sqlite --poll-seconds 1
   ```

   Use one replica, no exposed port, no HTTP health check and no Kalshi
   credentials for this public-feed pilot.
4. In the same project, under **Volumes**, attach a dedicated blank volume
   to `xrp-data-recorder` using **Single Read/Write**. Set the **container
   mount path** to `/persistent`. Leave the volume subpath at its default,
   so the container sees the volume root. Keep the existing `xrp-bot-data`
   volume attached to the existing bot. Stop if no free dedicated volume
   is available or the panel quotes a charge.

## Verification after separate deployment approval

Check the build log for Python **3.11.x**, pip installation of the included
requirements, and a successful image build. When the authorized deployment
starts, open the recorder container's **Shell** using the running service.

```sh
python --version
test -w /persistent && awk '$5 == "/persistent" {print; mounted=1} END {exit !mounted}' /proc/self/mountinfo
python -c 'import sqlite3; db=sqlite3.connect("file:/persistent/xrp-events.sqlite?mode=ro",uri=True); print(db.execute("SELECT kind, COUNT(*), MAX(receipt_ms) FROM events GROUP BY kind ORDER BY kind").fetchall())'
```

The mount command must print a match. The query must return `book`, `trade`
and `xrp` rows once the feeds are active. Run it again after a minute to
confirm timestamps or counts advance. Settlement rows appear after markets
resolve. After a controlled restart, verify that the same journal retains
earlier rows and that fresh observations arrive. A running container alone
does not prove feed activity.
