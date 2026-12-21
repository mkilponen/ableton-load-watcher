# -*- coding: utf-8 -*-
from __future__ import absolute_import, unicode_literals

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPANION = os.path.join(ROOT, "companion")
if COMPANION not in sys.path:
    sys.path.insert(0, COMPANION)

from paths import default_user_library, remote_scripts_dir  # noqa: E402


class PathTests(unittest.TestCase):
    def test_macos_default_library(self):
        path = default_user_library("darwin")
        self.assertTrue(path.endswith(os.path.join("Music", "Ableton", "User Library")))

    def test_windows_default_library_uses_documents_or_music(self):
        path = default_user_library("win32")
        self.assertTrue(
            path.endswith(os.path.join("Documents", "Ableton", "User Library"))
            or path.endswith(os.path.join("Music", "Ableton", "User Library"))
        )

    def test_remote_scripts_folder_name(self):
        path = remote_scripts_dir("/tmp/User Library", "darwin")
        self.assertTrue(path.endswith(os.path.join("User Library", "Remote Scripts")))


if __name__ == "__main__":
    unittest.main()
