import json
import logging
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from prospective.colocated import (
    can_record, limits, stop, recorder_environment
)
from prospective.retention import maintenance

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

ROOT = Path.home() / "servers/XRP-Bot"
DATA = Path.home() / "servers/XRP-Bot-data"
DATABASE = DATA / "research/xrp-public-recorder/events.sqlite"
CONFIG = DATA / "maintenance/retention.json"

MIB = 1048576
shutdown = False
child = None
next_cleanup = 0
next_start = 0
paused = False
pressure = False


def request_shutdown(signum, frame):
    global shutdown
    shutdown = True


def storage_usage():
    total = 0
    for suffix in ("", "-wal", "-shm", "-journal"):
        path = Path(str(DATABASE) + suffix)
        try:
            total += path.stat().st_size
        except FileNotFoundError:
            pass
    return total


signal.signal(signal.SIGTERM, request_shutdown)
signal.signal(signal.SIGINT, request_shutdown)

try:
    while not shutdown:
        try:
            policy = json.loads(CONFIG.read_text())
            now = time.monotonic()

            usage = storage_usage()
            free = shutil.disk_usage(DATABASE.parent).free

            soft = policy["soft_limit_mib"] * MIB
            hard = policy["hard_limit_mib"] * MIB
            reserve = policy["minimum_free_disk_mib"] * MIB

            permitted = (
                can_record(DATABASE)
                and usage < hard
                and free > reserve
            )

            if not permitted:
                stop(child)
                child = None

                if not paused:
                    logging.warning(
                        "Recorder paused by storage protection"
                    )
                    paused = True
                    next_cleanup = 0

            if usage >= soft and not pressure:
                next_cleanup = 0

            pressure = usage >= soft

            if now >= next_cleanup:
                next_cleanup = now + max(
                    60, policy["cleanup_interval_seconds"]
                )

                if policy["enabled"]:
                    if not policy["dry_run"]:
                        stop(child)
                        child = None

                    result = maintenance(DATABASE, CONFIG)
                    logging.info("Retention maintenance: %s", result)

                permitted = (
                    can_record(DATABASE)
                    and storage_usage() < hard
                    and shutil.disk_usage(DATABASE.parent).free > reserve
                )

            if shutdown:
                break

            if permitted:
                if paused:
                    logging.info("Storage available; recorder resuming")
                    paused = False

                if (
                    (child is None or child.poll() is not None)
                    and now >= next_start
                ):
                    logging.info("Starting independent XRP recorder")
                    next_start = now + 30

                    child = subprocess.Popen(
                        [
                            sys.executable,
                            "-u",
                            "-m",
                            "prospective.record",
                            str(DATABASE),
                            "--poll-seconds",
                            "1",
                        ],
                        cwd=ROOT,
                        env=recorder_environment(),
                        preexec_fn=limits,
                    )

            time.sleep(1)

        except Exception:
            stop(child)
            child = None
            logging.exception("Recorder maintenance error; retrying")
            for _ in range(30):
                if shutdown:
                    break
                time.sleep(1)

finally:
    stop(child)
    logging.info("Research recorder stopped")
