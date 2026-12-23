# -*- coding: utf-8 -*-
"""Ask the Remote Script to fire scene 1 once the estimate is fully ready."""

from __future__ import absolute_import, unicode_literals

READY_SCENE_INDEX = 1


def set_key_from_result(result):
    result = result or {}
    return (result.get("song_path") or "", result.get("song_name") or "")


class ReadySceneTrigger(object):
    """Decide when the companion should request playback for the current set."""

    def __init__(self, scene_index=READY_SCENE_INDEX):
        self.scene_index = scene_index
        self._requested_for = None

    def reset(self):
        self._requested_for = None

    def should_request(self, result):
        """True only when the estimate is done and this set has not been asked."""
        if not result or not result.get("connected"):
            return False
        if not result.get("fully_ready"):
            return False
        key = set_key_from_result(result)
        if self._requested_for == key:
            return False
        return True

    def mark_requested(self, result):
        self._requested_for = set_key_from_result(result)
