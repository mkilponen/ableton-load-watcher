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
SAVE_DIALOG_GRACE_SECONDS = 1.0
DISCARD_BUTTON = "Don't Save"
DISCARD_KEY = "d"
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


def _normalized_path(path):
    if not path:
        return ""
    return os.path.normcase(os.path.abspath(os.path.expanduser(str(path))))


def same_live_path(left, right):
    left_norm = _normalized_path(left)
    right_norm = _normalized_path(right)
    return bool(left_norm) and left_norm == right_norm


def live_window_count_script():
    """Count Live windows only. Do not walk other apps."""
    return """
tell application "System Events"
  if not (exists process "Live") then
    return "0"
  end if
  tell process "Live"
    return (count of windows) as text
  end tell
end tell
"""


def save_dialog_script(prompt_seen=False):
    """Dismiss Live's in-app save prompt without walking other applications.

    Live draws this prompt itself. It is not a normal macOS window, and
    `entire contents` can resolve to the frontmost app and flash other windows.
    Target process Live only. Click Don't Save if Live exposes that button.
    Otherwise send Live's Don't Save key, `d`, and only while the prompt is up.

    Use a quoted button name. `button buttonName` is not valid AppleScript
    and fails with Expected "then" but found identifier.
    """
    button = DISCARD_BUTTON.replace("\\", "\\\\").replace('"', '\\"')
    hint = "true" if prompt_seen else "false"
    key = DISCARD_KEY.replace("\\", "\\\\").replace('"', '\\"')
    return """
tell application "System Events"
  if not (exists process "Live") then
    return "no-live"
  end if
  tell process "Live"
    set promptHint to %s
    set discardName to "%s"
    set discardKey to "%s"
    set windowBits to {}
    set sawPrompt to promptHint
    set windowCount to count of windows
    repeat with i from 1 to windowCount
      try
        set w to window i
        set windowName to ""
        set windowSubrole to ""
        set windowSizeText to ""
        try
          set windowName to name of w as text
        end try
        try
          set windowSubrole to subrole of w as text
        end try
        try
          set windowSize to size of w
          set windowSizeText to ((item 1 of windowSize) as text) & "x" & ((item 2 of windowSize) as text)
        end try
        set end of windowBits to ((i as text) & ":" & windowName & ":" & windowSubrole & ":" & windowSizeText)
        try
          if exists button discardName of w then
            click button discardName of w
            return "clicked"
          end if
        end try
        try
          if exists sheet 1 of w then
            if exists button discardName of sheet 1 of w then
              click button discardName of sheet 1 of w
              return "clicked"
            end if
          end if
        end try
        if windowName contains "Save" or windowName contains "save" then
          set sawPrompt to true
        end if
        if windowSubrole is "AXDialog" or windowSubrole is "AXSystemDialog" then
          set sawPrompt to true
        end if
      end try
    end repeat
    if sawPrompt then
      if frontmost is false then
        set frontmost to true
      end if
      keystroke discardKey
      return "keyed"
    end if
    set AppleScript's text item delimiters to ","
    set windowText to windowBits as text
    set AppleScript's text item delimiters to ""
    return "none|windows=" & windowText
  end tell
end tell
""" % (
        hint,
        button,
        key,
    )


def _read_live_window_count(runner):
    try:
        text = str(runner(live_window_count_script()) or "0").strip()
        return int(text)
    except Exception:
        return None


def dismiss_save_dialog(
    platform=None,
    runner=None,
    sleeper=None,
    waiter=None,
    before_window_count=None,
    previous_path=None,
    expected_path=None,
    song_path_reader=None,
    pump=None,
    grace=None,
):
    """Press Don't Save if Live asks to save. Continue if the dialog never appears.

    The Remote Script cannot dismiss this dialog. macOS UI scripting through
    System Events needs Accessibility permission for the app that runs the watcher.
    Live's prompt is in-app, so a missing Accessibility button is not proof that
    the prompt is absent. After a short wait, if Live is still on the previous
    set, treat the prompt as up and send Live's Don't Save key to process Live.
    """
    platform = platform or sys.platform
    if platform != "darwin":
        return "skipped"
    runner = runner or _run_osascript
    sleeper = sleeper or time.sleep
    waiter = SAVE_DIALOG_WAIT_SECONDS if waiter is None else waiter
    grace = SAVE_DIALOG_GRACE_SECONDS if grace is None else grace
    started = time.time()
    deadline = started + float(waiter)
    last = "none"
    keyed = False
    while True:
        if pump is not None:
            try:
                pump()
            except Exception:
                pass
        current_path = None
        if song_path_reader is not None:
            try:
                current_path = song_path_reader()
            except Exception:
                current_path = None
        if expected_path and current_path is not None and same_live_path(current_path, expected_path):
            if keyed:
                return "clicked"
            return "none"
        prompt_seen = False
        if before_window_count is not None:
            now_count = _read_live_window_count(runner)
            if now_count is not None and now_count > int(before_window_count):
                prompt_seen = True
        elapsed = time.time() - started
        if (
            not prompt_seen
            and elapsed >= float(grace)
            and previous_path is not None
            and current_path is not None
            and expected_path
            and not same_live_path(current_path, expected_path)
            and (
                same_live_path(current_path, previous_path)
                or (not current_path and not previous_path)
            )
        ):
            prompt_seen = True
        try:
            last = runner(save_dialog_script(prompt_seen=prompt_seen))
        except Exception as exc:
            last = "error|%s" % exc
        if last == "clicked" or str(last).startswith("clicked"):
            return "clicked"
        if last == "keyed" or str(last).startswith("keyed"):
            keyed = True
        if time.time() >= deadline:
            if keyed:
                return last if last and last != "keyed" else "none|keyed-but-still-open"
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
    previous_path=None,
    song_path_reader=None,
    pump=None,
    runner=None,
):
    projects = load_projects(config_path)
    current = load_index(state_path)
    index = next_index(current, len(projects))
    platform = platform or sys.platform
    before_window_count = None
    if opener is None and platform == "darwin":
        before_window_count = _read_live_window_count(runner or _run_osascript)
    opened = open_live_set(projects[index], platform=platform, opener=opener)
    dismiss_result = "skipped"
    if dismisser is not None:
        dismiss_result = dismisser()
    elif opener is None:
        dismiss_result = dismiss_save_dialog(
            platform=platform,
            runner=runner,
            before_window_count=before_window_count,
            previous_path=previous_path,
            expected_path=opened,
            song_path_reader=song_path_reader,
            pump=pump,
        )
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
