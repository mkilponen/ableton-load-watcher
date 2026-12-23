# -*- coding: utf-8 -*-
"""Fire a Session View scene after the companion reports the set ready.

Live Scene indexes start at 0. Scene index 1 is the second clip row.
Keep this module compatible with Live 11's embedded Python 3.7.
"""

from __future__ import absolute_import, unicode_literals

READY_SCENE_INDEX = 1


def _text(value):
    if value is None:
        return ""
    try:
        return str(value)
    except Exception:
        return ""


def set_identity(song):
    """Return the current set key used to allow one fire per open set."""
    if song is None:
        return ("", "")
    name = ""
    path = ""
    try:
        name = _text(getattr(song, "name", ""))
    except Exception:
        name = ""
    try:
        path = _text(getattr(song, "file_path", ""))
    except Exception:
        path = ""
    return (path, name)


def fire_ready_scene(song, fired_for, scene_index=READY_SCENE_INDEX):
    """Fire scene_index once for this set.

    Returns (new_fired_for, fired). If this set was already fired, fired is
    False and the stored key is unchanged. A missing scene still consumes the
    once-per-set chance so a short set is not retried on every request.
    """
    identity = set_identity(song)
    if fired_for == identity:
        return fired_for, False
    scenes = []
    try:
        scenes = list(getattr(song, "scenes", []) or [])
    except Exception:
        scenes = []
    if scene_index < 0 or scene_index >= len(scenes):
        return identity, False
    scene = scenes[scene_index]
    fire = getattr(scene, "fire", None)
    if not callable(fire):
        return identity, False
    fire()
    return identity, True
