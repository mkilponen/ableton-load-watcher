# -*- coding: utf-8 -*-
from __future__ import absolute_import, unicode_literals

import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPANION = os.path.join(ROOT, "companion")
if COMPANION not in sys.path:
    sys.path.insert(0, COMPANION)

from watch import (  # noqa: E402
    content_is_too_small,
    force_terminal_if_tk_too_old,
    format_line,
    unusable_tk_reason,
    window_is_off_screen,
    write_json,
)


class GuiGuardTests(unittest.TestCase):
    def test_macos_tk_85_is_rejected(self):
        reason = unusable_tk_reason("darwin", 8.5)
        self.assertIsNotNone(reason)
        self.assertIn("Tk 8.5", reason)

    def test_macos_tk_86_is_allowed(self):
        self.assertIsNone(unusable_tk_reason("darwin", 8.6))

    def test_other_platforms_allow_older_tk(self):
        self.assertIsNone(unusable_tk_reason("linux", 8.5))
        self.assertIsNone(unusable_tk_reason("win32", 8.5))

    def test_collapsed_content_is_detected(self):
        self.assertTrue(content_is_too_small(1, 280))
        self.assertFalse(content_is_too_small(420, 280))

    def test_off_screen_window_is_detected(self):
        self.assertTrue(window_is_off_screen(-500, 40, 420, 280, 1440, 900))
        self.assertTrue(window_is_off_screen(40, 40, 0, 0, 1440, 900))
        self.assertFalse(window_is_off_screen(80, 80, 420, 280, 1440, 900))

    def test_headless_flag_is_left_alone(self):
        self.assertEqual(
            force_terminal_if_tk_too_old(["--headless"]),
            ["--headless"],
        )

    def test_status_line_waiting(self):
        line = format_line(
            {
                "percent": None,
                "connected": False,
                "detail": "Waiting for Ableton Live and the LoadWatcher control surface.",
            }
        )
        self.assertEqual(line, "LOADING STATUS -- Waiting for Live")

    def test_status_line_ready_has_no_errors(self):
        line = format_line(
            {
                "percent": 100,
                "connected": True,
                "fully_ready": True,
                "status": "Estimate: ready",
                "counts": {"missing": 0, "pending": 0},
            }
        )
        self.assertEqual(line, "LOADING STATUS 100% none")

    def test_status_line_hides_missing_sample_names_and_messages(self):
        line = format_line(
            {
                "percent": 70,
                "connected": True,
                "fully_ready": False,
                "status": "Samples missing",
                "counts": {"missing": 1, "pending": 0},
                "missing": [{"name": "Gone", "path": ""}],
            }
        )
        self.assertEqual(line, "LOADING STATUS 70% none")
        self.assertNotIn("Gone", line)
        self.assertNotIn("missing", line.lower())

    def test_status_line_keeps_other_errors_when_samples_are_missing(self):
        line = format_line(
            {
                "percent": 40,
                "connected": True,
                "fully_ready": False,
                "status": "Live busy",
                "counts": {"missing": 1, "pending": 1},
                "missing": [{"name": "Gone", "path": ""}],
            }
        )
        self.assertEqual(line, "LOADING STATUS 40% Live busy; 1 samples pending")
        self.assertNotIn("Gone", line)
        self.assertNotIn("missing", line.lower())

    def test_status_line_can_report_unknown_samples(self):
        line = format_line(
            {
                "percent": 55,
                "connected": True,
                "fully_ready": False,
                "status": "Samples unknown",
                "counts": {"missing": 0, "pending": 0, "unknown": 2},
            }
        )
        self.assertEqual(line, "LOADING STATUS 55% 2 samples unknown")

    def test_atomic_status_write_replaces_file(self):
        folder = os.path.join(ROOT, "tests")
        path = os.path.join(folder, "_status_write_test.json")
        try:
            write_json(path, {"percent": 10})
            write_json(path, {"percent": 20})
            with open(path, "r") as handle:
                payload = handle.read()
            self.assertIn('"percent": 20', payload)
            self.assertFalse(os.path.exists(path + ".tmp"))
        finally:
            for candidate in (path, path + ".tmp"):
                if os.path.exists(candidate):
                    os.remove(candidate)

    def test_python3_start_asks_for_dot_slash_start(self):
        proc = subprocess.Popen(
            [sys.executable, "start"],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        out, err = proc.communicate()
        self.assertEqual(proc.returncode, 1)
        self.assertIn(b"Run ./start instead of python3 start.", out)
        self.assertNotIn(b"SyntaxError", err)


if __name__ == "__main__":
    unittest.main()
