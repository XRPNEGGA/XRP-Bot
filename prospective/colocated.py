"""Opt-in Linux supervisor for the paper worker and a public-feed recorder."""
import argparse
import logging
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import time

MIB = 1024 * 1024
RESERVE = 1024 * MIB
JOURNAL_CAP = 5 * 1024 * MIB
RETRY_SECONDS = 30
LOG = logging.getLogger(__name__)


def limits():
    os.nice(10)
    ceiling = 192 * MIB
    _, hard = resource.getrlimit(resource.RLIMIT_AS)
    if hard != resource.RLIM_INFINITY:
        ceiling = min(ceiling, hard)
    resource.setrlimit(resource.RLIMIT_AS, (ceiling, ceiling))


def journal_path(mount, paper_state):
    """Use an explicit mounted filesystem separate from all paper filenames."""
    if not mount.is_mount() or not paper_state.resolve().is_relative_to(mount.resolve()):
        raise ValueError("Recorder requires the existing paper volume mount")
    directory = mount / "xrp-public-recorder"
    if directory.is_symlink() or paper_state.resolve().is_relative_to(directory.resolve()):
        raise ValueError("Unsafe recorder directory")
    directory.mkdir(exist_ok=True)
    return directory / "events.sqlite"


def can_record(path):
    import stat

    usage = 0

    for name in ("", "-wal", "-shm", "-journal"):
        file = path.with_name(path.name + name)

        try:
            info = file.lstat()
        except FileNotFoundError:
            continue

        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            return False

        usage += info.st_size

    stats = os.statvfs(path.parent)
    return stats.f_bavail * stats.f_frsize > RESERVE and usage < JOURNAL_CAP


def stop(child):
    if child is None or child.poll() is not None:
        return
    child.terminate()
    try:
        child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def recorder_environment():
    # CNB layers can resolve Python's shared library through LD_LIBRARY_PATH.
    # Keep the launcher-provided path while excluding paper and exchange secrets.
    inherited = ("PATH", "LD_LIBRARY_PATH", "VIRTUAL_ENV", "LANG", "LC_ALL", "TZ",
                 "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE",
                 "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
                 "http_proxy", "https_proxy", "all_proxy", "no_proxy")
    env = {key: os.environ[key] for key in inherited if key in os.environ}
    env["MALLOC_ARENA_MAX"] = "2"
    return env


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mount", type=Path, required=True)
    parser.add_argument("--poll-seconds", type=float, choices=(1, 3), default=3)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    shutdown = False

    def signal_shutdown(signum, frame):
        nonlocal shutdown
        shutdown = True

    signal.signal(signal.SIGTERM, signal_shutdown)
    signal.signal(signal.SIGINT, signal_shutdown)
    env = recorder_environment()
    worker = subprocess.Popen([sys.executable, "-u", "worker.py"])
    recorder = path = None
    suspended = False
    retry_at = 0
    try:
        try:
            if not os.environ.get("PAPER_SERVICE_TOKEN"):
                raise ValueError("Existing paper service is not configured")
            path = journal_path(args.mount, Path(os.environ["PAPER_STATE_PATH"]))
        except (KeyError, OSError, ValueError) as exc:
            LOG.error("Recorder disabled, worker continues: %s", exc)
        while not shutdown and worker.poll() is None:
            if path is not None and not suspended:
                try:
                    permitted = can_record(path)
                except OSError:
                    LOG.exception("Recorder storage check failed")
                    permitted = False
                if not permitted:
                    stop(recorder)
                    suspended = True
                    LOG.warning("Recorder stopped at storage guard; paper worker continues")
                elif (recorder is None or recorder.poll() is not None) and time.monotonic() >= retry_at:
                    if recorder is not None:
                        LOG.warning("Restarting recorder after exit %s", recorder.returncode)
                    retry_at = time.monotonic() + RETRY_SECONDS
                    try:
                        recorder = subprocess.Popen(
                            [sys.executable, "-u", "-m", "prospective.record", str(path),
                             "--poll-seconds", str(args.poll_seconds)],
                            env=env, preexec_fn=limits,
                        )
                    except (OSError, subprocess.SubprocessError):
                        LOG.exception("Recorder launch failed; paper worker continues")
            time.sleep(1)
        return 0 if shutdown else worker.returncode if worker.returncode and worker.returncode > 0 else 1
    finally:
        stop(recorder)
        stop(worker)


if __name__ == "__main__":
    sys.exit(main())
