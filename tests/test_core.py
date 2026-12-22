import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from grab_video import core

# Stands in for yt-dlp so the tests need no network.
FAKE = """
import sys
args = sys.argv[1:]
link = args[-1]
if "fail" in link:
    print("ERROR: no such video")
    sys.exit(1)
folder = args[args.index("-P") + 1]
result = args[args.index("--print-to-file") + 2]
print("[download]  50.0% of 1.00MiB")
video = folder + "/video.mp4"
open(video, "wb").write(b"x")
open(result, "w", encoding="utf-8").write(video + "\\n")
"""


def finish(download):
    download.start()
    deadline = time.time() + 30
    while not download.done and time.time() < deadline:
        time.sleep(0.05)
    return download


class CoreTests(unittest.TestCase):
    def test_find_link(self):
        self.assertEqual(core.find_link("look: https://youtu.be/abc123 lol"), "https://youtu.be/abc123")
        self.assertEqual(core.find_link("no link here"), "")
        self.assertEqual(core.find_link(None), "")

    def test_quality_sets_resolution_and_name(self):
        for label, height in core.QUALITIES.items():
            command = core.build_command(["yt-dlp"], "https://x.test/v", label, "folder", "out")
            self.assertIn(f"vcodec:h264,res:{height},acodec:aac", command)
            self.assertIn(f"%(title).60B_%(id)s_{label.lower()}.%(ext)s", command)
            self.assertEqual(command[-2:], ["--", "https://x.test/v"])

    def test_download_success_and_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = Path(temp) / "fake.py"
            fake.write_text(FAKE, encoding="utf-8")
            with mock.patch.object(core, "ytdlp_command", return_value=[sys.executable, str(fake)]):
                good = finish(core.Download("https://x.test/ok", "Best", temp))
                self.assertEqual(good.error, "")
                self.assertTrue(good.path.is_file())
                self.assertEqual(good.percent, 100.0)

                bad = finish(core.Download("https://x.test/fail", "Low", temp))
                self.assertIsNone(bad.path)
                self.assertIn("no such video", bad.error)

    def test_missing_ytdlp(self):
        with mock.patch.object(core, "ytdlp_command", return_value=None):
            result = finish(core.Download("https://x.test/v", "Best", tempfile.gettempdir()))
        self.assertIn("yt-dlp", result.error)

    @unittest.skipUnless(os.environ.get("CI"), "overwrites the clipboard, so only runs in CI")
    def test_copy_file(self):
        with tempfile.TemporaryDirectory() as temp:
            video = Path(temp) / "it's a video.mp4"
            video.write_bytes(b"x")
            self.assertTrue(core.copy_file(video))


if __name__ == "__main__":
    unittest.main()
