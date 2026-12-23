# -*- coding: utf-8 -*-
"""Walk the Ableton project list used by the next command."""

from __future__ import absolute_import, unicode_literals

import json
import os
import subprocess
import sys

from paths import companion_data_dir


CONTROL_HOST = "127.0.0.1"
CONTROL_PORT = 18766


def playlist_state_path(platform=None):
    return os.path.join(companion_data_dir(platform), "playlist.json")


def projects_config_candidates(root=None, platform=None):
    root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return [
        os.path.join(companion_data_dir(platform), "projects.json"),
        os.path.join(root, "projects.json"),
        os.path.join(os.getcwd(), "projects.json"),
    ]


def find_projects_config(root=None, platform=None):
    for path in projects_config_candidates(root=root, platform=platform):
        if os.path.isfile(path):
            return path
    return None


def load_projects(path):
    with open(path, "r") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError("projects.json must be a JSON object")
    projects = payload.get("projects")
    if not isinstance(projects, list) or not projects:
        raise ValueError("projects.json needs a non-empty projects list")
    cleaned = []
    for item in projects:
        text = str(item).strip()
        if text:
            cleaned.append(text)
    if not cleaned:
        raise ValueError("projects.json needs a non-empty projects list")
    return cleaned


def load_index(path):
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r") as handle:
            payload = json.load(handle)
        return int(payload.get("index"))
    except Exception:
        return None


def save_index(path, index):
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    tmp = path + ".tmp"
    with open(tmp, "w") as handle:
        json.dump({"index": int(index)}, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def next_index(current, count):
    """Return the next list position. After the last project, wrap to the first."""
    if count <= 0:
        raise ValueError("project list is empty")
    if current is None:
        return 0
    return (int(current) + 1) % int(count)


def open_live_set(path, platform=None, opener=None):
    """Open a .als in the running Live.

    Live's Remote Script API cannot open another set. On macOS this uses
    Launch Services `open`, which hands the .als to the registered Live app.
    """
    platform = platform or sys.platform
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(path):
        raise ValueError("project file not found: %s" % path)
    if opener is not None:
        opener(path)
        return path
    if platform != "darwin":
        raise ValueError("opening a Live Set is implemented for macOS")
    subprocess.check_call(["open", path])
    return path


def advance_playlist(config_path, state_path, opener=None, platform=None):
    projects = load_projects(config_path)
    current = load_index(state_path)
    index = next_index(current, len(projects))
    opened = open_live_set(projects[index], platform=platform, opener=opener)
    save_index(state_path, index)
    return {
        "ok": True,
        "index": index,
        "path": opened,
        "count": len(projects),
        "wrapped": current is not None and index == 0,
        "method": "macos-open",
    }
