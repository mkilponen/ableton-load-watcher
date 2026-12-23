# -*- coding: utf-8 -*-
from __future__ import absolute_import, unicode_literals

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPANION = os.path.join(ROOT, "companion")
if COMPANION not in sys.path:
    sys.path.insert(0, COMPANION)

from playlist import (  # noqa: E402
    advance_playlist,
    companion_code_stamp,
    dismiss_save_dialog,
    live_window_count_script,
    load_index,
    load_projects,
    next_index,
    save_dialog_script,
    save_index,
)


class PlaylistTests(unittest.TestCase):
    def test_sample_config_lists_projects(self):
        path = os.path.join(ROOT, "projects.json")
        projects = load_projects(path)
        self.assertEqual(projects, ["/path/one.als", "/path/two.als"])

    def test_first_next_opens_the_first_project(self):
        self.assertEqual(next_index(None, 3), 0)

    def test_repeated_next_walks_the_list(self):
        self.assertEqual(next_index(0, 3), 1)
        self.assertEqual(next_index(1, 3), 2)

    def test_end_of_list_wraps_to_the_first_project(self):
        self.assertEqual(next_index(2, 3), 0)

    def test_advance_remembers_position_and_wraps(self):
        folder = tempfile.mkdtemp()
        config = os.path.join(folder, "projects.json")
        state = os.path.join(folder, "playlist.json")
        one = os.path.join(folder, "one.als")
        two = os.path.join(folder, "two.als")
        for path in (one, two):
            with open(path, "w") as handle:
                handle.write("set")
        with open(config, "w") as handle:
            json.dump({"projects": [one, two]}, handle)
        opened = []

        def opener(path):
            opened.append(path)

        first = advance_playlist(config, state, opener=opener, platform="darwin")
        second = advance_playlist(config, state, opener=opener, platform="darwin")
        third = advance_playlist(config, state, opener=opener, platform="darwin")
        self.assertEqual(first["index"], 0)
        self.assertEqual(second["index"], 1)
        self.assertEqual(third["index"], 0)
        self.assertTrue(third["wrapped"])
        self.assertEqual(opened, [one, two, one])
        self.assertEqual(load_index(state), 0)
        save_index(state, 1)
        self.assertEqual(load_index(state), 1)

    def test_save_dialog_script_presses_discard_buttons(self):
        script = save_dialog_script()
        hinted = save_dialog_script(prompt_seen=True)
        self.assertIn('discardName to "Don\'t Save"', script)
        self.assertIn("button discardName", script)
        self.assertNotIn('button "No"', script)
        self.assertNotIn("button buttonName", script)
        self.assertIn('process "Live"', script)
        self.assertNotIn("entire contents", script)
        self.assertNotIn("frontmost is true", script)
        self.assertIn("window i", script)
        self.assertIn("keystroke discardKey", script)
        self.assertIn('discardKey to "d"', script)
        self.assertNotIn("command down", script)
        self.assertIn("set promptHint to false", script)
        self.assertIn("set promptHint to true", hinted)
        self.assertIn('process "Live"', live_window_count_script())
        self.assertNotIn("entire contents", live_window_count_script())

    def test_dismiss_continues_when_dialog_does_not_appear(self):
        calls = []

        def runner(_script):
            calls.append("poll")
            return "none"

        result = dismiss_save_dialog(
            platform="darwin",
            runner=runner,
            sleeper=lambda _seconds: None,
            waiter=0,
        )
        self.assertEqual(result, "none")
        self.assertEqual(calls, ["poll"])

    def test_dismiss_stops_after_pressing_no(self):
        calls = []

        def runner(_script):
            calls.append("poll")
            return "clicked"

        result = dismiss_save_dialog(
            platform="darwin",
            runner=runner,
            sleeper=lambda _seconds: None,
            waiter=4,
        )
        self.assertEqual(result, "clicked")
        self.assertEqual(calls, ["poll"])

    def test_advance_asks_to_dismiss_save_dialog(self):
        folder = tempfile.mkdtemp()
        config = os.path.join(folder, "projects.json")
        state = os.path.join(folder, "playlist.json")
        one = os.path.join(folder, "one.als")
        with open(one, "w") as handle:
            handle.write("set")
        with open(config, "w") as handle:
            json.dump({"projects": [one]}, handle)
        dismissed = []

        result = advance_playlist(
            config,
            state,
            opener=lambda _path: None,
            platform="darwin",
            dismisser=lambda: dismissed.append("no") or "clicked",
        )
        self.assertEqual(dismissed, ["no"])
        self.assertEqual(result["save_dialog"], "clicked")

    def test_dismiss_returns_seen_dialog_details_when_click_fails(self):
        def runner(_script):
            return "none|windows=1::AXStandardWindow:1200x800"

        result = dismiss_save_dialog(
            platform="darwin",
            runner=runner,
            sleeper=lambda _seconds: None,
            waiter=0,
        )
        self.assertIn("AXStandardWindow", result)
        self.assertIn("1200x800", result)

    def test_dismiss_sends_dont_save_key_only_after_prompt_is_detected(self):
        scripts = []

        def runner(script):
            scripts.append(script)
            if "count of windows" in script and "discardName" not in script:
                return "2"
            if "set promptHint to true" in script:
                return "keyed"
            return "none|windows=1::AXStandardWindow:1200x800"

        result = dismiss_save_dialog(
            platform="darwin",
            runner=runner,
            sleeper=lambda _seconds: None,
            waiter=0,
            before_window_count=1,
            previous_path="/tmp/old.als",
            expected_path="/tmp/new.als",
            song_path_reader=lambda: "/tmp/old.als",
            grace=0,
        )
        self.assertTrue(any("set promptHint to true" in script for script in scripts))
        self.assertEqual(result, "none|keyed-but-still-open")

    def test_dismiss_does_not_send_key_before_prompt_evidence(self):
        scripts = []

        def runner(script):
            scripts.append(script)
            if "count of windows" in script and "discardName" not in script:
                return "1"
            return "none|windows=1::AXStandardWindow:1200x800"

        result = dismiss_save_dialog(
            platform="darwin",
            runner=runner,
            sleeper=lambda _seconds: None,
            waiter=0,
            before_window_count=1,
            previous_path="/tmp/old.als",
            expected_path="/tmp/new.als",
            song_path_reader=lambda: "/tmp/old.als",
            grace=10,
        )
        self.assertEqual(result, "none|windows=1::AXStandardWindow:1200x800")
        self.assertTrue(scripts)
        self.assertTrue(all("set promptHint to false" in script or "discardName" not in script for script in scripts))

    def test_dismiss_stops_when_the_new_set_is_already_open(self):
        calls = []

        def runner(script):
            calls.append(script)
            return "none|windows=1:"

        result = dismiss_save_dialog(
            platform="darwin",
            runner=runner,
            sleeper=lambda _seconds: None,
            waiter=4,
            previous_path="/tmp/old.als",
            expected_path="/tmp/new.als",
            song_path_reader=lambda: "/tmp/new.als",
        )
        self.assertEqual(result, "none")
        self.assertEqual(calls, [])

    def test_code_stamp_changes_when_companion_file_changes(self):
        folder = tempfile.mkdtemp()
        for name in ("playlist.py", "watch.py", "estimate.py", "trigger.py"):
            with open(os.path.join(folder, name), "w") as handle:
                handle.write(name)
        first = companion_code_stamp(folder)
        with open(os.path.join(folder, "playlist.py"), "w") as handle:
            handle.write("changed")
        self.assertNotEqual(first, companion_code_stamp(folder))


if __name__ == "__main__":
    unittest.main()
