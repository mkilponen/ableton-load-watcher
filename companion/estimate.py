# -*- coding: utf-8 -*-
"""Estimate how completely a Live Set and its samples appear loaded.

Ableton Live does not publish a load-progress percentage through the Live
Object Model. This module turns observed snapshots into a labelled estimate.
"""

from __future__ import absolute_import, unicode_literals

import os
import sys

STABLE_SNAPSHOTS = 6
STRUCTURE_WEIGHT = 0.30
SAMPLE_WEIGHT = 0.70
PENDING_CREDIT = 0.35
UNKNOWN_CREDIT = 0.20
UNRESPONSIVE_SECONDS = 1.6
LOADING_DIALOG_MARKERS = ("load", "opening", "import", "analys")
FIRST_SNAPSHOT_CAP = 25
UNSETTLED_CAP = 40


def _text(value):
    if value is None:
        return ""
    return str(value).strip()


def _int(value, default=-1):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def normalize_sample_path(path):
    """Normalize separators and dots before any disk comparison."""
    path = _text(path)
    if not path:
        return ""
    path = path.replace("\\", os.sep).replace("/", os.sep)
    return os.path.normpath(path)


def path_compare_key(path, platform=None):
    """Key used to collapse duplicate references. macOS compares without case."""
    path = normalize_sample_path(path)
    if not path:
        return ""
    platform = platform or sys.platform
    if platform == "darwin" or str(platform).startswith("win"):
        return path.lower()
    return path


def resolve_sample_path(path, song_path):
    """Return an absolute path when the companion can form one."""
    path = normalize_sample_path(path)
    if not path:
        return ""
    if os.path.isabs(path):
        return path
    song_path = normalize_sample_path(song_path)
    if song_path:
        base = os.path.dirname(song_path)
        return os.path.normpath(os.path.join(base, path))
    return path


def default_disk_exists(path):
    """True if the file is present, False if missing, None if unchecked."""
    if not path:
        return False
    try:
        return os.path.isfile(path)
    except Exception:
        return None


def classify_sample(sample, song_path="", disk_exists=None):
    """Classify one sample reference as ready, pending, missing, or unknown."""
    if disk_exists is None:
        disk_exists = default_disk_exists
    path = _text(sample.get("path"))
    length = _int(sample.get("length"), -1)
    resolved = resolve_sample_path(path, song_path)
    exists = None
    unresolved = False
    if not path:
        exists = False
    elif resolved and os.path.isabs(resolved):
        exists = disk_exists(resolved)
    else:
        unresolved = True

    if not path:
        status = "missing"
        reason = "Live reported an empty sample path"
    elif exists is False:
        status = "missing"
        reason = "sample file is not on disk"
    elif unresolved or exists is None:
        status = "unknown"
        reason = "sample path could not be classified reliably"
    elif length <= 0:
        status = "pending"
        reason = "Live has no sample length yet"
    else:
        status = "ready"
        reason = "path present and Live reports a sample length"
    return {
        "status": status,
        "reason": reason,
        "path": path,
        "resolved_path": resolved,
        "length": length,
        "kind": sample.get("kind") or "",
        "track": sample.get("track") or "",
        "name": sample.get("name") or "",
        "device": sample.get("device") or "",
        "disk_exists": exists,
    }


def unique_samples(classified):
    """Collapse repeated references to the same file, keeping the worst status."""
    rank = {"missing": 0, "unknown": 1, "pending": 2, "ready": 3}
    by_key = {}
    anonymous = 0
    for item in classified:
        key = path_compare_key(item.get("resolved_path") or item.get("path"))
        if not key:
            anonymous += 1
            key = "missing:%s:%s:%s" % (
                item.get("track"),
                item.get("name"),
                anonymous,
            )
        previous = by_key.get(key)
        if previous is None or rank[item["status"]] < rank[previous["status"]]:
            by_key[key] = item
    return list(by_key.values())


def snapshot_fingerprint(snapshot):
    song = snapshot.get("song") or {}
    samples = snapshot.get("samples") or []
    sample_bits = []
    for sample in samples:
        sample_bits.append(
            (
                _text(sample.get("path")),
                _int(sample.get("length"), -1),
                _text(sample.get("kind")),
            )
        )
    sample_bits.sort()
    scan = snapshot.get("scan") or {}
    return (
        _text(song.get("file_path")),
        _text(song.get("name")),
        _int(song.get("track_count"), 0),
        _int(song.get("return_count"), 0),
        _int(song.get("scene_count"), 0),
        _int(song.get("session_clips"), 0),
        _int(song.get("arrangement_clips"), 0),
        _int(song.get("audio_clips"), 0),
        _int(song.get("midi_clips"), 0),
        bool(scan.get("complete", True)),
        tuple(sample_bits),
    )


def dialog_looks_like_loading(message):
    text = _text(message).lower()
    if not text:
        return False
    for marker in LOADING_DIALOG_MARKERS:
        if marker in text:
            return True
    return False


def _clip_total(song):
    return _int(song.get("session_clips"), 0) + _int(song.get("arrangement_clips"), 0)


class LoadEstimator(object):
    """Track snapshot history and produce a labelled load estimate."""

    def __init__(self, disk_exists=None, stable_needed=STABLE_SNAPSHOTS):
        self.disk_exists = disk_exists or default_disk_exists
        self.stable_needed = stable_needed
        self._path_cache = {}
        self.reset()

    def reset(self):
        self._fingerprint = None
        self._stable_count = 0
        self._peak_clips = 0
        self._peak_samples = 0
        self._set_key = None
        self._last_result = None
        self._path_cache = {}
        self._last_seq = None

    def _cached_resolve(self, path, song_path):
        key = (_text(path), _text(song_path))
        cached = self._path_cache.get(key)
        if cached is not None:
            return cached
        resolved = resolve_sample_path(path, song_path)
        self._path_cache[key] = resolved
        return resolved

    def update(self, snapshot=None, connected=False, seconds_since_snapshot=None):
        if not connected or snapshot is None:
            result = self._disconnected_result(seconds_since_snapshot)
            self._last_result = result
            return result

        song = snapshot.get("song") or {}
        set_key = (_text(song.get("file_path")), _text(song.get("name")))
        if self._set_key is None:
            self._set_key = set_key
        elif set_key != self._set_key:
            self.reset()
            self._set_key = set_key

        seq = snapshot.get("seq")
        if seq is not None:
            try:
                seq = int(seq)
            except (TypeError, ValueError):
                seq = None
        if seq is not None and self._last_seq is not None and seq < self._last_seq:
            # Sequence went backwards: Live or the Remote Script started a new session.
            self.reset()
            self._set_key = set_key
        if seq is not None:
            self._last_seq = seq

        fingerprint = snapshot_fingerprint(snapshot)
        if fingerprint == self._fingerprint:
            self._stable_count += 1
        else:
            self._fingerprint = fingerprint
            self._stable_count = 1

        clip_total = _clip_total(song)
        sample_refs = snapshot.get("samples") or []
        if clip_total > self._peak_clips:
            self._peak_clips = clip_total
        if len(sample_refs) > self._peak_samples:
            self._peak_samples = len(sample_refs)

        classified = []
        for sample in sample_refs:
            item = classify_sample(sample, song.get("file_path"), self.disk_exists)
            cached_path = self._cached_resolve(sample.get("path"), song.get("file_path"))
            if cached_path:
                item["resolved_path"] = cached_path
            classified.append(item)
        unique = unique_samples(classified)

        scan = snapshot.get("scan") or {}
        scan_complete = bool(scan.get("complete", True))
        dialog_loading = dialog_looks_like_loading(snapshot.get("dialog_message"))
        unresponsive = (
            seconds_since_snapshot is not None
            and seconds_since_snapshot > UNRESPONSIVE_SECONDS
        )
        stable = (
            self._stable_count >= self.stable_needed
            and scan_complete
            and not dialog_loading
            and not unresponsive
        )
        # A positive sample_length only means Live has a length value. Waveforms
        # can still be drawing after that, so samples stay pending until the
        # snapshot has settled and Live is answering.
        samples_settled = stable
        if not samples_settled:
            for item in unique:
                if item["status"] == "ready":
                    item["status"] = "pending"
                    item["reason"] = (
                        "Live reported a sample length, but the set is still "
                        "settling and waveforms may still be drawing"
                    )
        ready = [item for item in unique if item["status"] == "ready"]
        pending = [item for item in unique if item["status"] == "pending"]
        missing = [item for item in unique if item["status"] == "missing"]
        unknown = [item for item in unique if item["status"] == "unknown"]

        structure = self._structure_score(
            clip_total=clip_total,
            sample_count=len(sample_refs),
            scan_complete=scan_complete,
            stable=stable,
            dialog_loading=dialog_loading,
            unresponsive=unresponsive,
        )
        samples_score = self._sample_score(unique, scan_complete)

        raw = 100.0 * (STRUCTURE_WEIGHT * structure + SAMPLE_WEIGHT * samples_score)
        percent = int(round(raw))
        if percent < 0:
            percent = 0
        if percent > 100:
            percent = 100

        fully_ready = (
            stable
            and scan_complete
            and not pending
            and not missing
            and not unknown
            and not unresponsive
            and not dialog_loading
        )
        if not fully_ready and percent >= 100:
            percent = 99
        if self._stable_count <= 1:
            percent = min(percent, FIRST_SNAPSHOT_CAP)
        if not stable or unresponsive or dialog_loading:
            percent = min(percent, UNSETTLED_CAP)
        if unresponsive:
            # Live often stops answering while a set is opening. Hold the last
            # estimate rather than inventing progress during the silence.
            if self._last_result and self._last_result.get("percent") is not None:
                percent = min(percent, self._last_result["percent"])
            else:
                percent = min(percent, FIRST_SNAPSHOT_CAP)

        status, detail = self._status_text(
            song=song,
            unique=unique,
            ready=ready,
            pending=pending,
            missing=missing,
            unknown=unknown,
            stable=stable,
            scan_complete=scan_complete,
            dialog_loading=dialog_loading,
            unresponsive=unresponsive,
            fully_ready=fully_ready,
            snapshot=snapshot,
        )

        result = {
            "percent": percent,
            "is_estimate": True,
            "label": "estimate",
            "status": status,
            "detail": detail,
            "connected": True,
            "stable": stable,
            "fully_ready": fully_ready,
            "structure_score": round(structure, 4),
            "sample_score": round(samples_score, 4),
            "stable_count": self._stable_count,
            "song_name": _text(song.get("name")) or "Untitled",
            "song_path": _text(song.get("file_path")),
            "live_version": _text(snapshot.get("live_version")),
            "counts": {
                "tracks": _int(song.get("track_count"), 0),
                "clips": clip_total,
                "audio_clips": _int(song.get("audio_clips"), 0),
                "sample_refs": len(sample_refs),
                "samples": len(unique),
                "ready": len(ready),
                "pending": len(pending),
                "missing": len(missing),
                "unknown": len(unknown),
            },
            "confidence": self._confidence(
                scan_complete=scan_complete,
                stable=stable,
                unknown_count=len(unknown),
                unresponsive=unresponsive,
                dialog_loading=dialog_loading,
                scan_errors=_int(scan.get("errors"), 0),
            ),
            "seq": seq,
            "missing": missing,
            "pending": pending,
            "unknown": unknown,
            "scan_complete": scan_complete,
            "dialog_message": _text(snapshot.get("dialog_message")),
        }
        self._last_result = result
        return result

    def _structure_score(
        self,
        clip_total,
        sample_count,
        scan_complete,
        stable,
        dialog_loading,
        unresponsive,
    ):
        score = 0.50  # Live answered and the song object was readable.
        if scan_complete:
            score += 0.20
        if self._peak_clips > 0:
            score += 0.10 * min(1.0, float(clip_total) / float(self._peak_clips))
        else:
            score += 0.10
        if self._peak_samples > 0:
            score += 0.10 * min(1.0, float(sample_count) / float(self._peak_samples))
        else:
            score += 0.10
        if stable:
            score = 1.0
        if dialog_loading:
            score = min(score, 0.60)
        if unresponsive:
            score = min(score, 0.70)
        if not scan_complete:
            score = min(score, 0.85)
        if score > 1.0:
            score = 1.0
        return score

    def _sample_score(self, unique, scan_complete):
        if not unique:
            return 1.0 if scan_complete else 0.50
        total = float(len(unique))
        credit = 0.0
        for item in unique:
            if item["status"] == "ready":
                credit += 1.0
            elif item["status"] == "pending":
                credit += PENDING_CREDIT
            elif item["status"] == "unknown":
                credit += UNKNOWN_CREDIT
        return credit / total

    def _confidence(
        self,
        scan_complete,
        stable,
        unknown_count,
        unresponsive,
        dialog_loading,
        scan_errors,
    ):
        """How complete the observed data is. This is not the load percentage."""
        score = 1.0
        if not scan_complete:
            score -= 0.30
        if scan_errors:
            score -= min(0.20, 0.05 * float(scan_errors))
        if unknown_count:
            score -= min(0.30, 0.05 * float(unknown_count))
        if unresponsive:
            score -= 0.40
        if dialog_loading:
            score -= 0.20
        if not stable:
            score -= 0.15
        if score < 0.0:
            score = 0.0
        if score > 1.0:
            score = 1.0
        percent = int(round(score * 100.0))
        if percent >= 80:
            label = "high"
        elif percent >= 50:
            label = "medium"
        else:
            label = "low"
        return {"score": percent, "label": label}

    def _status_text(
        self,
        song,
        unique,
        ready,
        pending,
        missing,
        unknown,
        stable,
        scan_complete,
        dialog_loading,
        unresponsive,
        fully_ready,
        snapshot,
    ):
        name = _text(song.get("name")) or "Untitled set"
        if unresponsive:
            return (
                "Live busy",
                "No fresh snapshot. Live often stops answering while a set is opening.",
            )
        if dialog_loading:
            return (
                "Live dialog",
                _text(snapshot.get("dialog_message")) or "Live is showing a dialog.",
            )
        if not scan_complete:
            return (
                "Scanning",
                "The set is large; this snapshot was truncated and is incomplete.",
            )
        if not stable:
            return (
                "Watching load",
                "Live may still be drawing waveforms. A sample length alone is not treated as ready.",
            )
        if missing:
            return (
                "Samples missing",
                "%s of %s samples are missing or offline."
                % (len(missing), len(unique)),
            )
        if unknown:
            return (
                "Samples unknown",
                "%s of %s samples could not be classified reliably."
                % (len(unknown), len(unique)),
            )
        if pending:
            return (
                "Samples pending",
                "%s of %s samples have no length from Live yet."
                % (len(pending), len(unique)),
            )
        if fully_ready:
            if unique:
                return (
                    "Estimate: ready",
                    "%s looks settled. %s observed samples stayed ready after the set stopped changing."
                    % (name, len(ready)),
                )
            return (
                "Estimate: ready",
                "%s looks settled. No audio samples were observed." % name,
            )
        return ("Watching", "Collecting observations from Live.")

    def _disconnected_result(self, seconds_since_snapshot):
        detail = "Waiting for Ableton Live and the LoadWatcher control surface."
        if seconds_since_snapshot is not None:
            detail = "Lost the connection to Live."
        return {
            "percent": None,
            "is_estimate": True,
            "label": "estimate",
            "status": "Waiting for Live",
            "detail": detail,
            "connected": False,
            "stable": False,
            "fully_ready": False,
            "structure_score": 0.0,
            "sample_score": 0.0,
            "stable_count": 0,
            "song_name": "",
            "song_path": "",
            "live_version": "",
            "counts": {
                "tracks": 0,
                "clips": 0,
                "audio_clips": 0,
                "sample_refs": 0,
                "samples": 0,
                "ready": 0,
                "pending": 0,
                "missing": 0,
                "unknown": 0,
            },
            "confidence": {"score": 0, "label": "low"},
            "seq": None,
            "missing": [],
            "pending": [],
            "unknown": [],
            "scan_complete": False,
            "dialog_message": "",
        }
