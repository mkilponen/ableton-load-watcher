# -*- coding: utf-8 -*-
from __future__ import absolute_import, unicode_literals

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPANION = os.path.join(ROOT, "companion")
if COMPANION not in sys.path:
    sys.path.insert(0, COMPANION)

from estimate import LoadEstimator, classify_sample, unique_samples  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
PRESENT = {
    "/tmp/Demo Project/Samples/kick.wav",
    "/tmp/Demo Project/Samples/snare.wav",
}


def load_fixture(name):
    with open(os.path.join(FIXTURES, name), "r") as handle:
        return json.load(handle)


def disk_exists(path):
    return path in PRESENT


def settle(estimator, snapshot, times=6):
    result = None
    for _ in range(times):
        result = estimator.update(snapshot=snapshot, connected=True, seconds_since_snapshot=0.1)
    return result


class EstimateTests(unittest.TestCase):
    def test_disconnected_has_no_percent(self):
        estimator = LoadEstimator(disk_exists=disk_exists)
        result = estimator.update(connected=False)
        self.assertIsNone(result["percent"])
        self.assertTrue(result["is_estimate"])
        self.assertEqual(result["status"], "Waiting for Live")

    def test_empty_set_reaches_ready_estimate(self):
        estimator = LoadEstimator(disk_exists=disk_exists)
        snapshot = load_fixture("empty_set.json")
        early = estimator.update(snapshot=snapshot, connected=True, seconds_since_snapshot=0.1)
        self.assertLess(early["percent"], 100)
        result = settle(estimator, snapshot)
        self.assertEqual(result["percent"], 100)
        self.assertTrue(result["fully_ready"])
        self.assertTrue(result["is_estimate"])
        self.assertEqual(result["label"], "estimate")

    def test_ready_samples_reach_100_after_stability(self):
        estimator = LoadEstimator(disk_exists=disk_exists)
        result = settle(estimator, load_fixture("samples_ready.json"))
        self.assertEqual(result["percent"], 100)
        self.assertEqual(result["counts"]["samples"], 2)
        self.assertEqual(result["counts"]["ready"], 2)
        self.assertEqual(result["counts"]["missing"], 0)

    def test_first_snapshot_does_not_jump_when_lengths_appear(self):
        estimator = LoadEstimator(disk_exists=disk_exists)
        result = estimator.update(
            snapshot=load_fixture("samples_ready.json"),
            connected=True,
            seconds_since_snapshot=0.1,
        )
        self.assertLessEqual(result["percent"], 25)
        self.assertEqual(result["counts"]["ready"], 0)
        self.assertEqual(result["counts"]["pending"], 2)
        self.assertFalse(result["fully_ready"])
        self.assertEqual(result["status"], "Watching load")

    def test_unsettled_lengths_stay_below_old_97_jump(self):
        estimator = LoadEstimator(disk_exists=disk_exists)
        snapshot = load_fixture("samples_ready.json")
        result = None
        for _ in range(3):
            result = estimator.update(
                snapshot=snapshot, connected=True, seconds_since_snapshot=0.1
            )
        self.assertLessEqual(result["percent"], 40)
        self.assertEqual(result["counts"]["ready"], 0)
        self.assertFalse(result["stable"])

    def test_pending_sample_stays_below_100(self):
        estimator = LoadEstimator(disk_exists=disk_exists)
        result = settle(estimator, load_fixture("samples_pending.json"))
        self.assertLess(result["percent"], 100)
        self.assertEqual(result["counts"]["pending"], 1)
        self.assertEqual(result["status"], "Samples pending")
        self.assertFalse(result["fully_ready"])

    def test_missing_sample_stays_below_100(self):
        estimator = LoadEstimator(disk_exists=disk_exists)
        result = settle(estimator, load_fixture("samples_missing.json"))
        self.assertLess(result["percent"], 100)
        self.assertEqual(result["counts"]["missing"], 1)
        self.assertEqual(result["status"], "Samples missing")

    def test_loading_dialog_caps_estimate(self):
        estimator = LoadEstimator(disk_exists=disk_exists)
        result = settle(estimator, load_fixture("loading_dialog.json"))
        self.assertLess(result["percent"], 100)
        self.assertEqual(result["status"], "Live dialog")
        self.assertFalse(result["stable"])

    def test_structure_change_resets_stability(self):
        estimator = LoadEstimator(disk_exists=disk_exists)
        first = load_fixture("samples_pending.json")
        settle(estimator, first)
        second = load_fixture("samples_ready.json")
        result = estimator.update(snapshot=second, connected=True, seconds_since_snapshot=0.1)
        self.assertLess(result["percent"], 100)
        self.assertFalse(result["stable"])

    def test_unresponsive_live_is_labelled_busy(self):
        estimator = LoadEstimator(disk_exists=disk_exists)
        snapshot = load_fixture("samples_ready.json")
        settle(estimator, snapshot)
        result = estimator.update(
            snapshot=snapshot, connected=True, seconds_since_snapshot=3.0
        )
        self.assertEqual(result["status"], "Live busy")
        self.assertLess(result["percent"], 100)

    def test_classify_empty_path_as_missing(self):
        item = classify_sample({"path": "", "length": -1}, disk_exists=disk_exists)
        self.assertEqual(item["status"], "missing")

    def test_unique_samples_keep_worst_status(self):
        items = [
            classify_sample(
                {"path": "/tmp/Demo Project/Samples/kick.wav", "length": 10},
                disk_exists=disk_exists,
            ),
            classify_sample(
                {"path": "/tmp/Demo Project/Samples/kick.wav", "length": -1},
                disk_exists=disk_exists,
            ),
        ]
        unique = unique_samples(items)
        self.assertEqual(len(unique), 1)
        self.assertEqual(unique[0]["status"], "pending")


if __name__ == "__main__":
    unittest.main()
