# -*- coding: utf-8 -*-
"""Walk the Ableton project list used by the next command."""

from __future__ import absolute_import, unicode_literals

import hashlib
import json
import os
import subprocess
import sys
import time

from paths import companion_data_dir


CONTROL_HOST = "127.0.0.1"
CONTROL_PORT = 18766
SAVE_DIALOG_WAIT_SECONDS = 8.0
SAVE_DIALOG_POLL_SECONDS = 0.25
DISCARD_BUTTON = "Don't Save"
NEXT_REPLY_TIMEOUT = 20.0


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


def companion_code_stamp(companion_dir=None):
    """Identify the companion code that is actually loaded."""
    companion_dir = companion_dir or os.path.dirname(os.path.abspath(__file__))
    digest = hashlib.sha256()
    for name in ("playlist.py", "watch.py", "estimate.py", "trigger.py"):
        path = os.path.join(companion_dir, name)
        digest.update(name.encode("utf-8"))
        if os.path.isfile(path):
            with open(path, "rb") as handle:
                digest.update(handle.read())
    return digest.hexdigest()


def save_dialog_script():
    """AppleScript that clicks Live's Don't Save button.

    Use a quoted button name. `button buttonName` is not valid AppleScript
    and fails with Expected "then" but found identifier.
    """
    button = DISCARD_BUTTON.replace('"', '\\"')
    return """
tell application "System Events"
  if not (exists process "Live") then
    return "no-live"
  end if
  tell process "Live"
    set frontmost to true
    set windowCount to count of windows
    repeat with i from 1 to windowCount
      set w to window i
      try
        if exists button "%s" of w then
          click button "%s" of w
          return "clicked"
        end if
      end try
      set sawSaveDialog to false
      try
        set elems to entire contents of w
        repeat with e in elems
          try
            set elemName to name of e as text
            if elemName is "%s" then
              click e
              return "clicked"
            end if
            if elemName contains "Don't Save" or elemName contains "Save changes" or elemName contains "before closing" then
              set sawSaveDialog to true
            end if
          end try
        end repeat
      end try
      if sawSaveDialog then
        keystroke "d" using command down
        return "clicked"
      end if
    end repeat
    set windowBits to {}
    set buttonBits to {}
    set textBits to {}
    repeat with i from 1 to windowCount
      try
        set w to window i
        set windowName to ""
        try
          set windowName to name of w as text
        end try
        set end of windowBits to ((i as text) & ":" & windowName)
        set elems to entire contents of w
        repeat with e in elems
          try
            set elemName to name of e as text
            if elemName is not "" then
              set elemRole to ""
              try
                set elemRole to role of e as text
              end try
              if elemRole is "AXButton" then
                set end of buttonBits to elemName
              else
                set end of textBits to elemName
              end if
            end if
          end try
        end repeat
      end try
    end repeat
    set AppleScript's text item delimiters to ","
    set windowText to windowBits as text
    set buttonText to buttonBits as text
    set seenText to textBits as text
    set AppleScript's text item delimiters to ""
    return "none|windows=" & windowText & " buttons=" & buttonText & " texts=" & seenText
  end tell
end tell
""" % (
        button,
        button,
        button,
    )


def dismiss_save_dialog(platform=None, runner=None, sleeper=None, waiter=None):
    """Press Don't Save if Live asks to save. Continue if the dialog never appears.

    The Remote Script cannot dismiss this dialog. macOS UI scripting through
    System Events needs Accessibility permission for the app that runs the watcher.
    """
    platform = platform or sys.platform
    if platform != "darwin":
        return "skipped"
    runner = runner or _run_osascript
    sleeper = sleeper or time.sleep
    waiter = SAVE_DIALOG_WAIT_SECONDS if waiter is None else waiter
    deadline = time.time() + float(waiter)
    last = "none"
    while True:
        try:
            last = runner(save_dialog_script())
        except Exception as exc:
            last = "error|%s" % exc
        if last == "clicked" or str(last).startswith("clicked"):
            return "clicked"
        if time.time() >= deadline:
            return last or "none"
        sleeper(SAVE_DIALOG_POLL_SECONDS)


def _run_osascript(script):
    proc = subprocess.Popen(
        ["osascript"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    payload = script.encode("utf-8")
    out, err = proc.communicate(payload)
    if isinstance(out, bytes):
        out = out.decode("utf-8", "replace")
    if isinstance(err, bytes):
        err = err.decode("utf-8", "replace")
    if proc.returncode != 0:
        detail = (err or out or "osascript failed").strip().replace("\n", " ")
        raise RuntimeError(detail)
    return (out or "").strip()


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


def advance_playlist(
    config_path,
    state_path,
    opener=None,
    platform=None,
    dismisser=None,
):
    projects = load_projects(config_path)
    current = load_index(state_path)
    index = next_index(current, len(projects))
    opened = open_live_set(projects[index], platform=platform, opener=opener)
    dismiss_result = "skipped"
    if dismisser is not None:
        dismiss_result = dismisser()
    elif opener is None:
        dismiss_result = dismiss_save_dialog(platform=platform)
    save_index(state_path, index)
    return {
        "ok": True,
        "index": index,
        "path": opened,
        "count": len(projects),
        "wrapped": current is not None and index == 0,
        "method": "macos-open",
        "save_dialog": dismiss_result,
    }
