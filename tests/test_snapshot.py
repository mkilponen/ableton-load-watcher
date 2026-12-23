# -*- coding: utf-8 -*-
from __future__ import absolute_import, unicode_literals

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "LoadWatcher")
if SCRIPT not in sys.path:
    sys.path.insert(0, SCRIPT)

from snapshot import MAX_CLIPS_PER_TRACK, collect_snapshot  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fakes import FakeApp, Obj, audio_clip, midi_clip, rack, simpler, slot, track  # noqa: E402


class SnapshotTests(unittest.TestCase):
    def test_collects_clips_and_simpler_samples(self):
        kick = audio_clip("Kick", "/tmp/kick.wav", 44100)
        song = Obj(
            name="Demo",
            file_path="/tmp/Demo.als",
            tracks=[
                track(
                    "Audio",
                    slots=[slot(kick), slot(None)],
                    arrangement=[audio_clip("Snare", "/tmp/snare.wav", 1000)],
                    devices=[],
                ),
                track(
                    "MIDI",
                    slots=[slot(midi_clip("Bass"))],
                    devices=[simpler("/tmp/bass.wav", 8000)],
                ),
            ],
            return_tracks=[],
            master_track=track("Master"),
            scenes=[Obj(), Obj()],
        )
        snap = collect_snapshot(song, FakeApp(), tick=4)
        self.assertEqual(snap["type"], "snapshot")
        self.assertEqual(snap["song"]["name"], "Demo")
        self.assertEqual(snap["song"]["audio_clips"], 2)
        self.assertEqual(snap["song"]["midi_clips"], 1)
        self.assertEqual(snap["song"]["scene_count"], 2)
        paths = sorted(sample["path"] for sample in snap["samples"])
        self.assertEqual(paths, ["/tmp/bass.wav", "/tmp/kick.wav", "/tmp/snare.wav"])
        self.assertTrue(snap["scan"]["complete"])
        self.assertEqual(snap["live_version"], "12.1.5")

    def test_walks_drum_rack_pads(self):
        pad_simpler = simpler("/tmp/hat.wav", 2000, name="Hat")
        pad = Obj(chains=[Obj(devices=[pad_simpler])])
        drum_rack = rack("Kit", pads=[pad])
        song = Obj(
            name="Drums",
            file_path="/tmp/Drums.als",
            tracks=[track("Drums", devices=[drum_rack])],
            return_tracks=[],
            master_track=None,
            scenes=[],
        )
        snap = collect_snapshot(song, FakeApp())
        self.assertEqual(len(snap["samples"]), 1)
        self.assertEqual(snap["samples"][0]["path"], "/tmp/hat.wav")
        self.assertEqual(snap["samples"][0]["kind"], "device")

    def test_offline_clip_keeps_empty_path(self):
        song = Obj(
            name="Offline",
            file_path="/tmp/Offline.als",
            tracks=[
                track(
                    "Audio",
                    arrangement=[audio_clip("Gone", "", -1)],
                )
            ],
            return_tracks=[],
            master_track=None,
            scenes=[],
        )
        snap = collect_snapshot(song, FakeApp())
        self.assertEqual(snap["samples"][0]["path"], "")
        self.assertEqual(snap["samples"][0]["length"], -1)

    def test_empty_simpler_is_ignored(self):
        song = Obj(
            name="Empty",
            file_path="",
            tracks=[track("MIDI", devices=[simpler("", -1)])],
            return_tracks=[],
            master_track=None,
            scenes=[],
        )
        snap = collect_snapshot(song, FakeApp())
        self.assertEqual(snap["samples"], [])

    def test_snapshot_is_versioned_and_timed(self):
        song = Obj(
            name="Timed",
            file_path="/tmp/Timed.als",
            tracks=[],
            return_tracks=[],
            master_track=None,
            scenes=[],
        )
        snap = collect_snapshot(song, FakeApp(), tick=2)
        self.assertEqual(snap["type"], "snapshot")
        self.assertEqual(snap["v"], 1)
        self.assertIn("seq", snap)
        self.assertIn("timestamp", snap)
        self.assertIn("monotonic", snap)

    def test_clip_list_overflow_marks_scan_incomplete(self):
        slots = [slot(None) for _ in range(MAX_CLIPS_PER_TRACK + 1)]
        song = Obj(
            name="Huge",
            file_path="/tmp/Huge.als",
            tracks=[track("Audio", slots=slots)],
            return_tracks=[],
            master_track=None,
            scenes=[],
        )
        snap = collect_snapshot(song, FakeApp())
        self.assertFalse(snap["scan"]["complete"])
        self.assertTrue(snap["scan"]["truncated"])


if __name__ == "__main__":
    unittest.main()
