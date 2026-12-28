"""Offline tests for the installer. No network, voice or local model required."""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bootstrap
import runtime_env


class Installation(unittest.TestCase):
    def test_targets(self):
        for osname, arch in [*bootstrap.RELEASES, ("Windows", "AMD64")]:
            targets = bootstrap.packages(osname, arch)
            binaries = set()
            for url, sha, names in targets:
                self.assertTrue(url.startswith("https://"))
                self.assertRegex(sha, "^[0-9a-f]{64}$")
                binaries.update(Path(n).stem for n in names)
            self.assertEqual(binaries, {"ffmpeg", "ffprobe"})
        with self.assertRaises(RuntimeError):
            bootstrap.packages("Unknown system", "unknown")

    def test_checked_extraction(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d)
            archive = target / "tool.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("bin/tool", "tool")
                z.writestr("../unrelated", "ignored")
            with patch.object(bootstrap.subprocess, "run") as download:
                with self.assertRaises(RuntimeError):
                    bootstrap.fetch(("https://example.org", "0"*64, ("tool",)), target)
                self.assertFalse((target / "tool").exists())
                sha = hashlib.sha256(archive.read_bytes()).hexdigest()
                bootstrap.fetch(("https://example.org", sha, ("tool",)), target)
                self.assertEqual((target / "tool").read_text(), "tool")
                self.assertEqual(len(list(target.iterdir())), 2)
                self.assertEqual(download.call_count, 2)

    def test_check_does_not_install(self):
        with patch.object(bootstrap, "tools", side_effect=RuntimeError), patch.object(bootstrap, "fetch") as fetch:
            with self.assertRaises(RuntimeError):
                bootstrap.media(False)
            fetch.assert_not_called()

    def test_font(self):
        bootstrap.checksum(bootstrap.ROOT / "assets/ZCOOLKuaiLe-Regular.ttf", bootstrap.FONT_SHA)

    def test_local_path_once(self):
        with tempfile.TemporaryDirectory() as d, patch.object(runtime_env, "BIN", Path(d)), patch.dict(os.environ, {"PATH":"other"}):
            runtime_env.activate()
            runtime_env.activate()
            self.assertEqual(os.environ["PATH"].split(os.pathsep), [d, "other"])


if __name__ == "__main__":
    unittest.main()
