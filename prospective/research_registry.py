"""Persistent protection for prospective research windows."""

import fcntl
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from contextlib import contextmanager

ROOT = (
    Path.home()
    / "servers/XRP-Bot-data/maintenance/research"
)


@contextmanager
def locked_registry(root=ROOT):
    root = Path(root)
    with (root / "registry.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield root
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def load_registry(root):
    data = json.loads(
        (root / "registry.json").read_text()
    )
    if data["version"] != 1:
        raise ValueError("Unsupported registry version")

    if not isinstance(data["active"], dict):
        raise ValueError("Invalid active research registry")

    if not isinstance(data["completed"], dict):
        raise ValueError("Invalid completed research registry")

    return data


def atomic_write(path, content):
    temporary = path.with_suffix(".tmp")
    with temporary.open("wb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())

    temporary.replace(path)

    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save_registry(root, data):
    atomic_write(
        root / "registry.json",
        (json.dumps(data, indent=2) + "\n").encode()
    )


def timestamp(value):
    parsed = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )
    if parsed.tzinfo is None:
        raise ValueError("Timezone required")
    return int(parsed.timestamp() * 1000)


def register(manifest_path, root=ROOT):
    raw = Path(manifest_path).read_bytes()
    manifest = json.loads(raw)

    start = timestamp(manifest["start"])
    end = timestamp(manifest["end"])
    frozen = timestamp(manifest["frozen_at"])

    if not 0 < frozen < start < end:
        raise ValueError("Invalid research chronology")

    if end - start < 30 * 86400000:
        raise ValueError("Minimum 30-day research required")

    import time

    if start <= int(time.time() * 1000):
        raise ValueError(
            "Research must be registered before collection begins"
        )

    key = hashlib.sha256(raw).hexdigest()

    with locked_registry(root) as root:
        data = load_registry(root)

        if key in data["completed"]:
            raise ValueError("Research already completed")

        atomic_write(
            root / "active" / (key + ".json"),
            raw
        )

        data["active"][key] = {
            "start_ms": start,
            "end_ms": end
        }

        save_registry(root, data)

    return key


def protected_windows(root=ROOT):
    with locked_registry(root) as root:
        data = load_registry(root)
        return list(data["active"].values())


def complete(key, report_path, root=ROOT):
    """Release research only after preserving its completed report."""
    import time

    raw = Path(report_path).read_bytes()
    report = json.loads(raw)

    if report.get("manifest_sha256") != key:
        raise ValueError("Report does not match research manifest")

    with locked_registry(root) as root:
        data = load_registry(root)

        if key not in data["active"]:
            raise ValueError("Research is not registered")

        window = data["active"][key]

        if int(time.time() * 1000) < window["end_ms"]:
            raise ValueError("Research window has not ended")

        if report.get("observed_books", 0) <= 0:
            raise ValueError("Report contains no observed books")

        if report.get("official_results", 0) <= 0:
            raise ValueError("Report contains no official results")


        expected = (
            window["end_ms"] - window["start_ms"]
        ) // 900000

        if report.get("expected_windows") != expected:
            raise ValueError("Research duration mismatch")

        observed = report.get("observed_contracts", 0)
        resolved = report.get("official_results", 0)

        if not 0 < resolved <= observed <= expected:
            raise ValueError("Invalid research coverage")

        if resolved != expected:
            raise ValueError("Incomplete research coverage")

        comparisons = report.get("comparisons")

        if not isinstance(comparisons, dict):
            raise ValueError("Missing research comparisons")

        if not {"market", "no_trade"} <= comparisons.keys():
            raise ValueError("Missing research controls")

        manifest = root / "active" / (key + ".json")
        manifest_raw = manifest.read_bytes()

        if hashlib.sha256(manifest_raw).hexdigest() != key:
            raise ValueError("Manifest integrity check failed")

        atomic_write(
            root / "reports" / (key + ".json"),
            raw
        )

        atomic_write(
            root / "completed" / (key + ".json"),
            manifest_raw
        )

        data["completed"][key] = {
            **window,
            "completed_ms": int(time.time() * 1000),
            "report_sha256": hashlib.sha256(raw).hexdigest()
        }

        del data["active"][key]
        save_registry(root, data)

    return key


def main():
    import argparse
    import time

    parser = argparse.ArgumentParser(
        description="Manage protected research windows"
    )

    commands = parser.add_subparsers(
        dest="command", required=True
    )

    registration = commands.add_parser("register")
    registration.add_argument("manifest", type=Path)

    commands.add_parser("status")

    args = parser.parse_args()

    if args.command == "register":
        manifest = json.loads(args.manifest.read_text())
        start = timestamp(manifest["start"])

        if start <= int(time.time() * 1000):
            parser.error(
                "Advance registration requires a future start time"
            )

        key = register(args.manifest)
        print("Research protection registered:", key)

    elif args.command == "status":
        with locked_registry() as root:
            data = load_registry(root)
            print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
