# Ableton Load Watcher

A background helper for Ableton Live on macOS and Windows. It watches the open Live Set and shows a **load estimate** as a percentage.

Live does **not** publish a “percent loaded” value. The number on screen is an estimate built from what Live’s control-surface API can actually observe. The window and this README both label it as an estimate.

## What you run

Two pieces, both free, no Max for Live, no extra paid add-ons:

1. **LoadWatcher** — a MIDI Remote Script (Python) that Live loads as a Control Surface. It sits beside the set. You do not drop a device onto a track.
2. **Companion** — a small Python program you leave running. It prints one line: `LOADING STATUS <percentage> <errors>`.

The Remote Script reads the set. When the companion first reports the estimate done for that set, the script fires Session View scene index 1, the second clip row. It does not fire again until a different set is opened. It does not fire while the estimate is below done.

## Requirements

- Ableton Live 11 or Live 12 (Python 3 Remote Scripts). Live 10 and earlier are not supported.
- A normal Live install. Lite, Intro, Standard, and Suite can all use User Library Remote Scripts.
- Python 3 on the computer for the companion and installer. The user-facing commands are `start` and `start window`; they call `python3`. On macOS, Apple’s `/usr/bin/python3` uses Tk 8.5, which cannot draw the window. `start window` then falls back to the same terminal line. If Tk is missing, it also falls back to the terminal.
- Live 11 uses an older embedded Python. The Remote Script is written in that older syntax and ships as plain `.py` files.

## Install

From this folder:

```bash
python3 install.py
```

On Windows, `python install.py` is the same step. Helper scripts also exist:

- macOS: `scripts/install-macos.sh`
- Windows: `scripts/install-windows.bat`

If your User Library is not in the default place, pass it:

```bash
python3 install.py --user-library "/path/to/User Library"
```

The installer copies `LoadWatcher` into the User Library Remote Scripts folder and copies the companion to an application-data folder so you can start it later.

### Remote Script paths

Default User Library locations (Ableton’s defaults; yours may differ if you moved the library in Live’s Settings):

| System | User Library | Remote Script folder |
| --- | --- | --- |
| macOS | `~/Music/Ableton/User Library` | `~/Music/Ableton/User Library/Remote Scripts/LoadWatcher` |
| Windows | `~\Documents\Ableton\User Library` | `~\Documents\Ableton\User Library\Remote Scripts\LoadWatcher` |

If `Remote Scripts` does not exist, the installer creates it. The folder name must stay `Remote Scripts`.

Then:

1. Restart Live. New Remote Script folders are discovered only at launch.
2. Open **Settings / Preferences → Link, Tempo & MIDI**.
3. In a free **Control Surface** row, choose **LoadWatcher**.
4. Leave Input and Output as **None**. This script does not need MIDI ports.

If LoadWatcher does not appear, check Live’s `Log.txt`:

- macOS: `~/Library/Preferences/Ableton/Live x.x.x/Log.txt`
- Windows: `~\AppData\Roaming\Ableton\Live x.x.x\Preferences\Log.txt`

### Companion paths

After install, the companion lives here:

| System | Companion app folder | Status file |
| --- | --- | --- |
| macOS | `~/Library/Application Support/AbletonLoadWatcher/app` | `~/Library/Application Support/AbletonLoadWatcher/status.json` |
| Windows | `%LOCALAPPDATA%\AbletonLoadWatcher\app` | `%LOCALAPPDATA%\AbletonLoadWatcher\status.json` |

Launchers written by the installer:

- macOS: `~/Library/Application Support/AbletonLoadWatcher/start-load-watcher.command`
- Windows: `%LOCALAPPDATA%\AbletonLoadWatcher\start-load-watcher.bat`
- Windows background: `%LOCALAPPDATA%\AbletonLoadWatcher\start-load-watcher-background.bat`

## Start

If you installed earlier, refresh the Application Support copy and the `start` command. A `git pull` does not update that copy:

```bash
python3 install.py
```

From this folder, run:

```bash
./start
```

```bash
./start window
```

`python3 start` is the wrong command: `start` is the launcher, not a Python file. That command prints `Run ./start instead of python3 start.` `python3 start.py` still works, but the documented commands are `start` and `start window`.

After `python3 install.py`, open a **new Terminal**. The installer adds the Application Support folder to PATH in `~/.zshrc`, `~/.zprofile`, `~/.bashrc`, and `~/.bash_profile`, because macOS does not search `~/.local/bin` by default. Then:

```bash
start
```

```bash
start window
```

Both commands print or show only:

```text
LOADING STATUS <percentage> <errors>
```

`<percentage>` is the estimate, or `--` while Live is not connected. `<errors>` is the current problem list, or `none` if there are none. Missing sample names and missing-sample messages are not printed. Other problems, such as waiting for Live, Live busy, a dialog, an incomplete scan, or pending samples, can still appear. Example:

```text
LOADING STATUS -- Waiting for Live
```

Leave the command running. It reconnects on its own if Live was not ready yet. On this Mac, `python3` is Tk 8.5, so `start window` does not open a blank window; it keeps the same terminal line.

When the line first reaches done for the open set, Live starts playback on the second Session View row. The status line itself stays `LOADING STATUS <percentage> <errors>`. After `git pull`, run `python3 install.py` again and restart Live so both the Remote Script and the companion pick up this behaviour.

The latest reading is also written to `status.json`. The Remote Script listens on `127.0.0.1:18765` only.

## Next project

List Ableton sets in `projects.json`:

```json
{
  "projects": [
    "/path/one.als",
    "/path/two.als"
  ]
}
```

Replace those paths with real `.als` files. After install, the editable copy is `~/Library/Application Support/AbletonLoadWatcher/projects.json`. The watcher must already be running. In another Terminal:

```bash
./next
```

After install, open a new Terminal and run:

```bash
next
```

`next` does not start a second watcher. It asks the running watcher to open the next path. The first `next` opens the first project. Later calls walk the list and remember the position. After the last project, the next call wraps to the first.

Live’s Remote Script API cannot open another set. On macOS the watcher opens the `.als` with Launch Services `open`, which hands the file to the running Live. If Live then asks to save changes, that prompt is drawn inside Live. It is not a normal macOS window. The watcher talks only to the Live process. It clicks **Don’t Save** if Live exposes that button. If Live does not expose the button, the watcher sends `d`, Live’s Don’t Save key, and only while that prompt is up. It does not walk other applications. Discarding unsaved changes is intended. If that dialog does not appear, `next` continues. If the click fails, the watcher writes what it saw to `companion.log`. The status line does not change. The Remote Script cannot dismiss the dialog.

A `git pull` does not update a watcher that is already running, and it does not refresh the Application Support copy. `./start` and `./next` from this folder use this folder’s code. If an old watcher is still running, `./next` refuses and asks you to stop it and run `./start` again.

macOS must allow UI scripting: open **System Settings → Privacy & Security → Accessibility** and enable the app that runs the watcher, usually **Terminal**. If macOS asks to allow control of System Events, allow it.

When that new set is done loading, the existing behaviour still fires Session View scene index 1 once. The status line stays `LOADING STATUS <percentage> <errors>`.

## How the percentage is computed

This is an **estimate**. Live’s API has no load-progress property for a set or for sample decoding.

### What Live actually exposes

The Remote Script reads the Live Object Model:

- Whether Live is answering at all
- Set name and `.als` path (`Song.name`, `Song.file_path`)
- Track, return, and scene counts
- Session clips, Arrangement clips, and take-lane clips
- For audio clips: `file_path`, `sample_length`, `sample_rate`
- For Simpler (including Simpler inside racks and Drum Rack pads): the loaded sample’s `file_path` and `length`
- Live’s current dialog text, when a dialog is open
- Live’s version string

`sample_length` is documented as `-1` when no sample is available. An empty `file_path` is treated as missing or offline. A length greater than 0 is **not** enough to call a sample ready: Live can report a length while it is still drawing waveforms.

### What Live does not expose

- A percentage of set load or sample load
- Whether a sample is still being analysed or decoded, or whether Live is still drawing its waveform. A positive `sample_length` does not prove that drawing has finished
- Sampler multi-sample maps, Impulse slots, and most plug-in sample libraries
- Plugin instantiation progress
- Disk streaming state after the set is open (Live plays many samples from disk rather than loading every file fully into RAM)
- A reliable “set is opening” flag. While a large set loads, Live often stops answering the Remote Script. The companion then shows **Live busy** and holds the last estimate.

### The formula

The companion classifies each unique sample file as:

- **ready** — path present, file found on disk (when the path can be checked), Live reports a length greater than 0, **and** the snapshot has stayed unchanged while Live keeps answering
- **pending** — path present, but Live still reports no usable length, or a length is present while the set or waveforms are still settling
- **missing** — empty path, or the file is not on disk
- **unknown** — the path could not be resolved, or the disk check itself failed. Unknown is not treated as missing

Then:

- Structure score (30% of the estimate): Live answered, the scan finished, clip and sample counts have stopped growing, and the snapshot has been unchanged for several readings
- Sample score (70%): ready samples count fully, pending samples count as 0.35, unknown samples count as 0.20, missing samples count as 0
- If the set has no observed samples, the sample score is 100% once the scan is complete
- The first snapshot after a set opens is capped at **25%**. While Live is busy, a dialog is open, or the snapshot is still changing, the estimate stays at **40% or below**
- The estimate stays at **99% or below** until the snapshot is stable and every observed sample is ready
- Missing samples keep the estimate below 100% even after the set looks settled. They are not named or listed on the status line.
- Repeated uses of the same file count once. Paths are normalized before that comparison. On macOS the comparison ignores case
- `status.json` also stores a confidence score for how complete the observation is. That score is not printed on the status line

The status line is always an estimate, not a value Live reports. **100% means the observed indicators stayed settled.** It does not prove that every plugin, device, or audio process inside Live has finished starting.

## Protocol notes

The Remote Script and companion still use localhost JSON Lines, protocol version 1. Snapshots now carry a sequence number, wall-clock time, and a monotonic timestamp. The companion uses the monotonic clock to judge stale snapshots. A hello may include client name and capabilities; an older `{"cmd":"hello","v":1}` is still accepted. The companion sends `goodbye` when it can. When the estimate is fully ready, the companion sends `{"cmd":"fire_scene","scene":1}` and the Remote Script fires that scene once per set. If a snapshot cannot be sent because the previous bytes are still queued, that snapshot is skipped. Diagnostic counters live in the snapshot and in `status.json`. They are not printed.

While a companion is connected, snapshots stay at the previous cadence during change and slow down after the set looks unchanged. No companion means no snapshots.

## Known limits

- Not verified against a real Live session in the environment that built this tool. Syntax, snapshot walking against fake Live objects, and the percentage logic were tested with fixtures.
- The Live Python API is unofficial. Ableton does not document or support third-party Remote Scripts.
- Sampler, Impulse, and third-party plugins can hide samples the walker cannot see. Those files do not enter the estimate.
- Max for Live devices are not required and are not used.
- A custom User Library path must be passed to the installer.
- Cloud placeholders (for example iCloud files that are not downloaded) may look present on disk while Live still treats them as offline.
- Very large sets can truncate a scan. A clip list longer than the walk limit also marks the scan incomplete. The companion then refuses to call the set fully ready.
- Plugin load time is invisible. A set can show a high estimate while a plugin is still starting.
- Live may freeze the script during set open. Silence is treated as “Live busy”, not as 100%.
- The companion needs Python 3. Live’s own embedded Python is used only by the Remote Script.
- `status.json` is written to a temporary file and then replaced, so a reader should not see a half-written document.

## Uninstall

1. In Live, set the LoadWatcher Control Surface row back to None.
2. Delete the `LoadWatcher` folder from User Library `Remote Scripts`.
3. Delete the companion application-data folder listed above.
4. Stop the companion if it is still running.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

These tests use fixture snapshots and fake Live objects. They do not open Ableton.
