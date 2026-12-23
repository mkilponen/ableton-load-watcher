# -*- coding: utf-8 -*-
from __future__ import absolute_import, unicode_literals

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPANION = os.path.join(ROOT, "companion")
SCRIPT = os.path.join(ROOT, "LoadWatcher")
for path in (COMPANION, SCRIPT):
    if path not in sys.path:
        sys.path.insert(0, path)

from playback import fire_ready_scene  # noqa: E402
from trigger import ReadySceneTrigger  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fakes import Obj  # noqa: E402


class FakeScene(object):
    def __init__(self):
        self.fires = 0

    def fire(self):
        self.fires += 1


def ready_result(name="Demo Set", path="/tmp/Demo Set.als"):
    return {
        "connected": True,
        "fully_ready": True,
        "song_name": name,
        "song_path": path,
        "percent": 100,
    }


class TriggerTests(unittest.TestCase):
    def test_does_not_request_before_done(self):
        trigger = ReadySceneTrigger()
        result = ready_result()
        result["fully_ready"] = False
        result["percent"] = 99
        self.assertFalse(trigger.should_request(result))

    def test_requests_once_when_estimate_first_becomes_done(self):
        trigger = ReadySceneTrigger()
        result = ready_result()
        self.assertTrue(trigger.should_request(result))
        trigger.mark_requested(result)
        self.assertFalse(trigger.should_request(result))
        self.assertFalse(trigger.should_request(result))

    def test_requests_again_after_a_different_set_opens(self):
        trigger = ReadySceneTrigger()
        first = ready_result("Set A", "/tmp/A.als")
        trigger.mark_requested(first)
        self.assertFalse(trigger.should_request(first))
        second = ready_result("Set B", "/tmp/B.als")
        self.assertTrue(trigger.should_request(second))

    def test_script_fires_second_scene_once_per_set(self):
        scene0 = FakeScene()
        scene1 = FakeScene()
        song = Obj(
            name="Demo Set",
            file_path="/tmp/Demo Set.als",
            scenes=[scene0, scene1, FakeScene()],
        )
        fired_for, fired = fire_ready_scene(song, None)
        self.assertTrue(fired)
        self.assertEqual(scene0.fires, 0)
        self.assertEqual(scene1.fires, 1)
        fired_for, fired = fire_ready_scene(song, fired_for)
        self.assertFalse(fired)
        self.assertEqual(scene1.fires, 1)

        song.name = "Other Set"
        song.file_path = "/tmp/Other Set.als"
        fired_for, fired = fire_ready_scene(song, fired_for)
        self.assertTrue(fired)
        self.assertEqual(scene1.fires, 2)

    def test_script_does_not_fire_when_second_scene_is_missing(self):
        scene0 = FakeScene()
        song = Obj(name="Short", file_path="/tmp/Short.als", scenes=[scene0])
        fired_for, fired = fire_ready_scene(song, None)
        self.assertFalse(fired)
        self.assertEqual(scene0.fires, 0)
        fired_for, fired = fire_ready_scene(song, fired_for)
        self.assertFalse(fired)


if __name__ == "__main__":
    unittest.main()
