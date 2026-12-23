# -*- coding: utf-8 -*-
"""Read a Live Set snapshot from the Live Object Model.

This module never imports Live. Callers pass song and application objects,
so the same walk can run against fixtures in unit tests.

Live does not expose a load-progress percentage. The snapshot only records
what the LOM can actually answer: set identity, tracks, clips, sample paths,
and sample lengths.
"""

from __future__ import absolute_import, unicode_literals

import time

try:
    from .protocol import PROTOCOL_VERSION
except ImportError:  # pragma: no cover - unit tests import this module directly
    from protocol import PROTOCOL_VERSION

MAX_TRACKS = 512
MAX_CLIPS_PER_TRACK = 4096
MAX_DEVICES = 4000
MAX_SAMPLES = 8000
MAX_RACK_DEPTH = 8


def _safe_get(obj, name, default=None):
    if obj is None:
        return default
    try:
        return getattr(obj, name)
    except Exception:
        return default


def _safe_len(value):
    try:
        return len(value)
    except Exception:
        return 0


def _as_text(value):
    if value is None:
        return ""
    try:
        return str(value)
    except Exception:
        return ""


def _as_int(value, default=-1):
    try:
        return int(value)
    except Exception:
        return default


def _as_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def _live_version(application):
    if application is None:
        return ""
    getter = _safe_get(application, "get_version_string")
    if callable(getter):
        try:
            return _as_text(getter())
        except Exception:
            pass
    major = _safe_get(application, "get_major_version")
    minor = _safe_get(application, "get_minor_version")
    bugfix = _safe_get(application, "get_bugfix_version")
    parts = []
    for getter in (major, minor, bugfix):
        if callable(getter):
            try:
                parts.append(_as_text(getter()))
            except Exception:
                parts.append("")
    if any(parts):
        return ".".join(parts)
    return ""


def _dialog_message(application):
    return _as_text(_safe_get(application, "current_dialog_message", ""))


def _clip_record(clip, track_name, view_name):
    is_audio = bool(_safe_get(clip, "is_audio_clip", False))
    is_midi = bool(_safe_get(clip, "is_midi_clip", False))
    record = {
        "track": track_name,
        "view": view_name,
        "name": _as_text(_safe_get(clip, "name", "")),
        "is_audio": is_audio,
        "is_midi": is_midi,
        "path": "",
        "length": -1,
        "sample_rate": 0.0,
    }
    if is_audio:
        record["path"] = _as_text(_safe_get(clip, "file_path", ""))
        record["length"] = _as_int(_safe_get(clip, "sample_length", -1), -1)
        record["sample_rate"] = _as_float(_safe_get(clip, "sample_rate", 0.0), 0.0)
    return record


def _sample_from_clip(clip_record):
    return {
        "kind": "clip",
        "track": clip_record["track"],
        "device": "",
        "name": clip_record["name"],
        "path": clip_record["path"],
        "length": clip_record["length"],
        "sample_rate": clip_record["sample_rate"],
    }


def _sample_from_device(sample, track_name, device_name):
    if sample is None:
        return None
    path = _as_text(_safe_get(sample, "file_path", ""))
    length = _as_int(_safe_get(sample, "length", -1), -1)
    # An empty Simpler has no sample. Do not invent a missing-file row for it.
    if not path and length <= 0:
        return None
    return {
        "kind": "device",
        "track": track_name,
        "device": device_name,
        "name": device_name,
        "path": path,
        "length": length,
        "sample_rate": _as_float(_safe_get(sample, "sample_rate", 0.0), 0.0),
    }


class _WalkBudget(object):
    def __init__(self):
        self.devices = 0
        self.samples = 0
        self.truncated = False
        self.errors = 0


def _walk_device(device, track_name, samples, budget, depth):
    if device is None:
        return
    if budget.devices >= MAX_DEVICES or budget.samples >= MAX_SAMPLES:
        budget.truncated = True
        return
    if depth > MAX_RACK_DEPTH:
        budget.truncated = True
        return
    budget.devices += 1
    device_name = _as_text(_safe_get(device, "name", "")) or _as_text(
        _safe_get(device, "class_name", "")
    )
    try:
        sample_obj = _safe_get(device, "sample", None)
        sample_record = _sample_from_device(sample_obj, track_name, device_name)
        if sample_record is not None:
            samples.append(sample_record)
            budget.samples += 1
    except Exception:
        budget.errors += 1

    can_have_chains = bool(_safe_get(device, "can_have_chains", False))
    if can_have_chains:
        for chain in list(_safe_get(device, "chains", []) or []):
            _walk_chain(chain, track_name, samples, budget, depth + 1)
        for chain in list(_safe_get(device, "return_chains", []) or []):
            _walk_chain(chain, track_name, samples, budget, depth + 1)

    has_pads = bool(_safe_get(device, "has_drum_pads", False)) or bool(
        _safe_get(device, "can_have_drum_pads", False)
    )
    if has_pads:
        for pad in list(_safe_get(device, "drum_pads", []) or []):
            for chain in list(_safe_get(pad, "chains", []) or []):
                _walk_chain(chain, track_name, samples, budget, depth + 1)


def _walk_chain(chain, track_name, samples, budget, depth):
    if chain is None:
        return
    for device in list(_safe_get(chain, "devices", []) or []):
        _walk_device(device, track_name, samples, budget, depth)


def _walk_track(track, clips, samples, budget):
    track_name = _as_text(_safe_get(track, "name", ""))
    session_clips = 0
    arrangement_clips = 0
    audio_clips = 0
    midi_clips = 0

    slots = list(_safe_get(track, "clip_slots", []) or [])
    if len(slots) > MAX_CLIPS_PER_TRACK:
        budget.truncated = True
    for slot in slots[:MAX_CLIPS_PER_TRACK]:
        if not bool(_safe_get(slot, "has_clip", False)):
            continue
        clip = _safe_get(slot, "clip", None)
        if clip is None:
            continue
        record = _clip_record(clip, track_name, "session")
        clips.append(record)
        session_clips += 1
        if record["is_audio"]:
            audio_clips += 1
            samples.append(_sample_from_clip(record))
            budget.samples += 1
        elif record["is_midi"]:
            midi_clips += 1

    arrangement = list(_safe_get(track, "arrangement_clips", []) or [])
    if len(arrangement) > MAX_CLIPS_PER_TRACK:
        budget.truncated = True
    for clip in arrangement[:MAX_CLIPS_PER_TRACK]:
        if clip is None:
            continue
        record = _clip_record(clip, track_name, "arrangement")
        clips.append(record)
        arrangement_clips += 1
        if record["is_audio"]:
            audio_clips += 1
            samples.append(_sample_from_clip(record))
            budget.samples += 1
        elif record["is_midi"]:
            midi_clips += 1

    take_lanes = list(_safe_get(track, "take_lanes", []) or [])
    for lane in take_lanes:
        lane_clips = list(_safe_get(lane, "arrangement_clips", []) or [])
        if len(lane_clips) > MAX_CLIPS_PER_TRACK:
            budget.truncated = True
        for clip in lane_clips[:MAX_CLIPS_PER_TRACK]:
            if clip is None:
                continue
            record = _clip_record(clip, track_name, "take_lane")
            clips.append(record)
            arrangement_clips += 1
            if record["is_audio"]:
                audio_clips += 1
                samples.append(_sample_from_clip(record))
                budget.samples += 1
            elif record["is_midi"]:
                midi_clips += 1

    for device in list(_safe_get(track, "devices", []) or []):
        _walk_device(device, track_name, samples, budget, 0)

    return {
        "name": track_name,
        "session_clips": session_clips,
        "arrangement_clips": arrangement_clips,
        "audio_clips": audio_clips,
        "midi_clips": midi_clips,
        "frozen": bool(_safe_get(track, "is_frozen", False)),
    }


def collect_snapshot(song, application=None, tick=0):
    """Walk the current Live Set and return a JSON-serialisable snapshot."""
    started = time.time()
    budget = _WalkBudget()
    tracks_out = []
    clips = []
    samples = []

    song_name = _as_text(_safe_get(song, "name", ""))
    song_path = _as_text(_safe_get(song, "file_path", ""))
    tracks = list(_safe_get(song, "tracks", []) or [])
    return_tracks = list(_safe_get(song, "return_tracks", []) or [])
    master = _safe_get(song, "master_track", None)
    scenes = _safe_get(song, "scenes", []) or []

    all_tracks = tracks[:MAX_TRACKS]
    if len(tracks) > MAX_TRACKS:
        budget.truncated = True
    all_tracks.extend(return_tracks)
    if master is not None:
        all_tracks.append(master)

    for track in all_tracks:
        try:
            tracks_out.append(_walk_track(track, clips, samples, budget))
        except Exception:
            budget.errors += 1

    session_clips = 0
    arrangement_clips = 0
    audio_clips = 0
    midi_clips = 0
    for clip in clips:
        if clip["view"] == "session":
            session_clips += 1
        else:
            arrangement_clips += 1
        if clip["is_audio"]:
            audio_clips += 1
        elif clip["is_midi"]:
            midi_clips += 1

    elapsed_ms = int((time.time() - started) * 1000)
    return {
        "type": "snapshot",
        "v": PROTOCOL_VERSION,
        "seq": 0,
        "tick": int(tick),
        "timestamp": time.time(),
        "monotonic": time.monotonic(),
        "live_version": _live_version(application),
        "dialog_message": _dialog_message(application),
        "open_dialog_count": _as_int(_safe_get(application, "open_dialog_count", 0), 0),
        "song": {
            "name": song_name,
            "file_path": song_path,
            "track_count": _safe_len(tracks),
            "return_count": _safe_len(return_tracks),
            "scene_count": _safe_len(scenes),
            "session_clips": session_clips,
            "arrangement_clips": arrangement_clips,
            "audio_clips": audio_clips,
            "midi_clips": midi_clips,
        },
        "tracks": tracks_out,
        "samples": samples,
        "scan": {
            "complete": not budget.truncated,
            "truncated": budget.truncated,
            "errors": budget.errors,
            "device_count": budget.devices,
            "sample_refs": len(samples),
            "elapsed_ms": elapsed_ms,
        },
    }
