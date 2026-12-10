from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from prospective import colocated


class ColocatedRecorderTests(unittest.TestCase):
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
