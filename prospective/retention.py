"""Conservative retention for public research data."""
import json
import sqlite3
import time
from pathlib import Path
from contextlib import closing

RAW_KINDS = {"trade", "discovery", "xrp", "book"}
DAY_MS = 86400000


def _released_cleanup(database, config, now_ms=None):
    policy = json.loads(Path(config).read_text())

    if not policy["enabled"]:
        return {"status": "disabled"}

    if policy["require_research_release"] is not True:
        raise ValueError("Research protection must remain enabled")

    days = policy["retention_days"]
    if type(days) is not int or days < 30:
        raise ValueError("Minimum retention is 30 days")

    kinds = sorted(set(policy["eligible_kinds"]))
    if not kinds or not set(kinds) <= RAW_KINDS:
        raise ValueError("Unsafe deletion categories")

    now = int(time.time() * 1000) if now_ms is None else now_ms
    cutoff = now - days * DAY_MS
    windows = []

    for window in policy["released_windows"]:
        start = window["start_ms"]
        end = window["end_ms"]

        if type(start) is not int or type(end) is not int:
            raise ValueError("Invalid research window")

        if not 0 < start < end <= now:
            raise ValueError("Invalid research window")

        if end <= cutoff:
            windows.append((start, end))

    if not windows:
        return {
            "status": "protected",
            "eligible": 0,
            "deleted": 0
        }

    placeholders = ",".join("?" for _ in kinds)
    periods = " OR ".join(
        "(receipt_ms >= ? AND receipt_ms < ?)"
        for _ in windows
    )
    condition = (
        f"kind IN ({placeholders}) "
        f"AND receipt_ms < ? AND ({periods})"
    )

    params = kinds + [cutoff]
    for start, end in windows:
        params.extend([start, end])

    dry = policy["dry_run"]
    if type(dry) is not bool:
        raise ValueError("Invalid dry-run setting")

    path = Path(database).resolve()
    mode = "ro" if dry else "rw"

    with closing(sqlite3.connect(
        path.as_uri() + "?mode=" + mode,
        uri=True, timeout=15
    )) as db:
        if not dry:
            db.execute("BEGIN IMMEDIATE")

        count = db.execute(
            "SELECT COUNT(*) FROM events WHERE " + condition,
            params
        ).fetchone()[0]

        deleted = 0
        if not dry and count:
            deleted = db.execute(
                "DELETE FROM events WHERE " + condition,
                params
            ).rowcount
            db.commit()

    return {
        "status": "dry_run" if dry else "complete",
        "eligible": count,
        "deleted": deleted
    }


def reclaim_storage(database, minimum_free_mib=10240):
    """Reclaim unused SQLite pages during recorder maintenance."""
    import shutil

    path = Path(database).resolve()
    before = path.stat().st_size

    required = max(
        minimum_free_mib * 1048576,
        before * 2
    )

    if shutil.disk_usage(path.parent).free < required:
        return {"status": "insufficient_disk_space"}

    with closing(sqlite3.connect(
        path.as_uri() + "?mode=rw",
        uri=True, timeout=15
    )) as db:
        page_size = db.execute(
            "PRAGMA page_size"
        ).fetchone()[0]

        free_pages = db.execute(
            "PRAGMA freelist_count"
        ).fetchone()[0]

        reclaimable = page_size * free_pages

        if reclaimable < 32 * 1048576:
            return {
                "status": "not_needed",
                "reclaimable_bytes": reclaimable
            }

        checkpoint = db.execute(
            "PRAGMA wal_checkpoint(TRUNCATE)"
        ).fetchone()

        if checkpoint[0] != 0:
            return {"status": "database_busy"}

        db.execute("VACUUM")

        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

        if db.execute(
            "PRAGMA quick_check"
        ).fetchone()[0] != "ok":
            raise RuntimeError("Database integrity check failed")

    after = path.stat().st_size

    return {
        "status": "complete",
        "before_bytes": before,
        "after_bytes": after,
        "reclaimed_bytes": max(0, before-after)
    }


def maintenance(database, config):
    """Run one protected research maintenance cycle."""
    policy = json.loads(Path(config).read_text())

    result = cleanup(database, config)

    if not policy["enabled"] or policy["dry_run"]:
        return result

    result["storage"] = reclaim_storage(
        database,
        policy["minimum_free_disk_mib"]
    )

    return result


def cleanup(database, config, now_ms=None):
    policy = json.loads(Path(config).read_text())

    if not policy["enabled"]:
        return {"status": "disabled"}

    if policy.get("retention_mode") != "rolling":
        return _released_cleanup(database, config, now_ms)

    from prospective.research_registry import (
        locked_registry, load_registry
    )

    if policy.get("protect_active_research") is not True:
        raise ValueError("Research protection required")

    days = policy["retention_days"]
    if type(days) is not int or days < 30:
        raise ValueError("Minimum retention is 30 days")

    kinds = sorted(set(policy["eligible_kinds"]))
    if not kinds or not set(kinds) <= RAW_KINDS:
        raise ValueError("Unsafe deletion categories")

    dry = policy["dry_run"]
    if type(dry) is not bool:
        raise ValueError("Invalid dry-run setting")

    now = int(time.time() * 1000) if now_ms is None else now_ms
    cutoff = now - days * DAY_MS

    registry = Path(config).parent / "research"

    with locked_registry(registry) as root:
        data = load_registry(root)

        windows = (
            list(data["active"].values())
            + policy["protected_windows"]
        )

        placeholders = ",".join("?" for _ in kinds)
        condition = f"kind IN ({placeholders}) AND receipt_ms < ?"
        params = kinds + [cutoff]

        for window in windows:
            start = window["start_ms"]
            end = window["end_ms"]

            if type(start) is not int or type(end) is not int:
                raise ValueError("Invalid protected window")

            if not 0 < start < end:
                raise ValueError("Invalid protected chronology")

            condition += " AND NOT (receipt_ms >= ? AND receipt_ms < ?)"
            params.extend([start, end])

        path = Path(database).resolve()
        mode = "ro" if dry else "rw"

        with closing(sqlite3.connect(
            path.as_uri() + "?mode=" + mode,
            uri=True, timeout=15
        )) as db:

            if not dry:
                db.execute("BEGIN IMMEDIATE")

            count = db.execute(
                "SELECT COUNT(*) FROM events WHERE " + condition,
                params
            ).fetchone()[0]

            deleted = 0

            if not dry and count:
                for _ in range(30):
                    batch = db.execute(
                        "DELETE FROM events WHERE id IN ("
                        "SELECT id FROM events WHERE " + condition +
                        " AND id < (SELECT MAX(id) FROM events)"
                        " ORDER BY id LIMIT 5000)",
                        params
                    ).rowcount

                    db.commit()
                    deleted += batch

                    if batch < 5000:
                        break

                    db.execute("BEGIN IMMEDIATE")

        return {
            "status": "dry_run" if dry else "complete",
            "eligible": count,
            "deleted": deleted,
            "protected_windows": len(windows)
        }
