import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from prospective import colocated


class ColocatedRecorderTests(unittest.TestCase):
    def test_recorder_environment_preserves_buildpack_paths_without_secrets(self):
        source = {
            "PATH": "/layers/heroku_python/venv/bin:/usr/bin",
            "LD_LIBRARY_PATH": "/layers/heroku_python/python/lib",
            "VIRTUAL_ENV": "/layers/heroku_python/venv",
            "PAPER_SERVICE_TOKEN": "fixture",
            "PAPER_STATE_PATH": "/data/paper.json",
            "KALSHI_READ_KEY_ID": "fixture",
            "KALSHI_READ_KEY_FILE": "/secrets/key",
        }
        with patch.dict(os.environ, source, clear=True):
            self.assertEqual(colocated.recorder_environment(), {
                "PATH": source["PATH"],
                "LD_LIBRARY_PATH": source["LD_LIBRARY_PATH"],
                "VIRTUAL_ENV": source["VIRTUAL_ENV"],
                "MALLOC_ARENA_MAX": "2",
            })

    @unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("cc"),
                         "Requires a Linux C compiler")
    def test_layered_child_needs_loader_path(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            layer = root / "layer"
            layer.mkdir()
            library = layer / "libxrp_recorder_loader_fixture.so"
            source = root / "fixture.c"
            source.write_text("int layer_ready(void) { return 0; }\n")
            subprocess.run(["cc", "-shared", "-fPIC", str(source), "-o", str(library)],
                           check=True, capture_output=True)
            source.write_text("extern int layer_ready(void); int main(void) { return layer_ready(); }\n")
            executable = root / "layered-child"
            subprocess.run(["cc", str(source), "-L", str(layer), "-lxrp_recorder_loader_fixture",
                            "-o", str(executable)], check=True, capture_output=True)

            with patch.dict(os.environ, {"LD_LIBRARY_PATH": str(layer)}):
                env = colocated.recorder_environment()
            without_path = {key: value for key, value in env.items() if key != "LD_LIBRARY_PATH"}
            failed = subprocess.run([str(executable)], env=without_path, capture_output=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn(library.name.encode(), failed.stderr)
            subprocess.run([str(executable)], env=env, check=True, capture_output=True)

    def test_only_separate_directory_on_mounted_paper_volume(self):
        with TemporaryDirectory() as folder:
            mount = Path(folder)
            with self.assertRaisesRegex(ValueError, "volume mount"):
                colocated.journal_path(mount, mount / "paper.json")
            with patch.object(Path, "is_mount", return_value=True):
                path = colocated.journal_path(mount, mount / "paper.json")
                self.assertEqual(path, mount / "xrp-public-recorder/events.sqlite")
                with self.assertRaisesRegex(ValueError, "Unsafe"):
                    colocated.journal_path(mount, path)

    def test_reserve_and_journal_sidecar_limits(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "events.sqlite"
            space = SimpleNamespace(f_bavail=colocated.RESERVE+1, f_frsize=1)
            with patch("prospective.colocated.os.statvfs", return_value=space):
                self.assertTrue(colocated.can_record(path))
                sidecar = path.with_name(path.name + "-wal")
                with sidecar.open("wb") as file:
                    file.truncate(colocated.JOURNAL_CAP)
                self.assertFalse(colocated.can_record(path))
                sidecar.unlink()
                space.f_bavail = colocated.RESERVE
                self.assertFalse(colocated.can_record(path))

    def test_rejects_link_to_a_paper_file(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "events.sqlite"
            paper = path.with_name("paper.json")
            paper.write_text("{}")
            path.symlink_to(paper)
            self.assertFalse(colocated.can_record(path))
            path.unlink()
            path.hardlink_to(paper)
            self.assertFalse(colocated.can_record(path))
