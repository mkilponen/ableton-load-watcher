# -*- coding: utf-8 -*-
"""Walk the Ableton project list used by the next command."""

from __future__ import absolute_import, unicode_literals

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
DISCARD_BUTTONS = ("No", "Don't Save", "Don't save", "Don’t Save", "Don’t save")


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


def _applescript_list(values):
    parts = ['"%s"' % value.replace('"', '\\"') for value in values]
    return "{" + ", ".join(parts) + "}"


def save_dialog_script():
    """AppleScript that finds Live's save-changes dialog and presses discard.

    Live dialogs often expose nested buttons, and window names can be blank.
    Search every window and its entire contents instead of a direct button of
    the window. Use indexed windows: `repeat with w in windows` is unreliable.
    """
    buttons = _applescript_list(DISCARD_BUTTONS)
    return """
on clickDiscard(targetItem, buttonNames)
  repeat with buttonName in buttonNames
    try
      if exists button buttonName of targetItem then
        click button buttonName of targetItem
        return true
      end if
    end try
  end repeat
  try
    set elems to entire contents of targetItem
    repeat with e in elems
      try
        set elemName to name of e as text
        repeat with buttonName in buttonNames
          if elemName is (buttonName as text) then
            click e
            return true
          end if
        end repeat
      end try
    end repeat
  end try
  return false
end clickDiscard

on describeLive(liveProc)
  set windowBits to {}
  set buttonBits to {}
  set textBits to {}
  try
    set windowCount to count of windows of liveProc
  on error
    return "windows=unreadable"
  end try
  repeat with i from 1 to windowCount
    try
      set w to window i of liveProc
      set windowName to ""
      try
        set windowName to name of w as text
      end try
      set end of windowBits to (i as text) & ":" & windowName
      try
        set elems to entire contents of w
        repeat with e in elems
          try
            set elemName to name of e as text
            if elemName is not "" then
              set elemRole to ""
              try
                set elemRole to role of e as text
              end try
              if elemRole is "AXButton" or elemRole is "button" then
                set end of buttonBits to elemName
              else
                set end of textBits to elemName
              end if
            end if
          end try
        end repeat
      end try
    end try
  end repeat
  set AppleScript's text item delimiters to ","
  set windowText to windowBits as text
  set buttonText to buttonBits as text
  set seenText to textBits as text
  set AppleScript's text item delimiters to ""
  return "windows=" & windowText & " buttons=" & buttonText & " texts=" & seenText
end describeLive

tell application "System Events"
  set liveProc to missing value
  if exists process "Live" then
    set liveProc to process "Live"
  else
    repeat with p in processes
      try
        set procName to name of p as text
        if procName is "Live" or procName contains "Ableton" or procName contains "Live" then
          set liveProc to p
          exit repeat
        end if
      end try
    end repeat
  end if
  if liveProc is missing value then
    return "no-live"
  end if
  tell liveProc
    set frontmost to true
    set buttonNames to %s
    set windowCount to count of windows
    repeat with i from 1 to windowCount
      set w to window i
      if my clickDiscard(w, buttonNames) then
        return "clicked"
      end if
      try
        set sheetCount to count of sheets of w
        repeat with s from 1 to sheetCount
          if my clickDiscard(sheet s of w, buttonNames) then
            return "clicked"
          end if
        end repeat
      end try
    end repeat
    return "none|" & my describeLive(liveProc)
  end tell
end tell
""" % buttons


def dismiss_save_dialog(platform=None, runner=None, sleeper=None, waiter=None):
    """Press No / Don't Save if Live asks to save. Continue if the dialog never appears.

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
        ["osascript", "-e", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    out, err = proc.communicate()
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
