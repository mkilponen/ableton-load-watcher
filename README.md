# Ableton Load Watcher

A background helper for Ableton Live on macOS and Windows. It watches the open Live Set and shows a **load estimate** as a percentage.

Live does **not** publish a “percent loaded” value. The number on screen is an estimate built from what Live’s control-surface API can actually observe. The window and this README both label it as an estimate.

## What you run

Two pieces, both free, no Max for Live, no extra paid add-ons:

1. **LoadWatcher** — a MIDI Remote Script (Python) that Live loads as a Control Surface. It sits beside the set. You do not drop a device onto a track.
2. **Companion** — a small Python program you leave running. It shows the percentage in a always-on-top window, or in the terminal.

The Remote Script only reads the set. It does not change tracks, clips, or devices.

## Requirements

- Ableton Live 11 or Live 12 (Python 3 Remote Scripts). Live 10 and earlier are not supported.
- A normal Live install. Lite, Intro, Standard, and Suite can all use User Library Remote Scripts.
- Python 3 on the computer for the companion and installer. The official python.org builds include Tk, which the window needs. On macOS, start with `python3`, not `python`. Apple’s `/usr/bin/python3` uses Tk 8.5, which can open a blank window; the companion then prints the error and falls back to the terminal. If Tk is missing, it also falls back to the terminal.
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

On macOS, check which Python and Tk `python3` actually is:

```bash
python3 -c "import sys,tkinter; print(sys.executable); print(tkinter.TkVersion)"
```

If you installed earlier, refresh the Application Support copy and the launcher. A `git pull` does not update that copy:

```bash
python3 install.py
```

Then start from this folder, after Live is open with LoadWatcher selected:

```bash
python3 start.py
```

Or use the installed launcher:

```bash
python3 "$HOME/Library/Application Support/AbletonLoadWatcher/app/start.py"
```

```bash
open "$HOME/Library/Application Support/AbletonLoadWatcher/start-load-watcher.command"
```

Every start path refuses Tk older than 8.6 on macOS. Apple’s `/usr/bin/python3` reports Tk 8.5, which opens a blank window. In that case no window is opened: the terminal prints the error and keeps showing the estimate. Leave that running. It reconnects on its own if Live was not ready yet.

A window is opened only when this `python3` has Tk 8.6 or newer, such as a python.org or Homebrew build.

To keep it in the background with no window:

```bash
python3 start.py --background
```

The latest reading is always written to `status.json`. Terminal-only:

```bash
python3 start.py --headless
```

One reading, then exit:

```bash
python3 start.py --once
```

The Remote Script listens on `127.0.0.1:18765` only.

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

Then:

- Structure score (30% of the estimate): Live answered, the scan finished, clip and sample counts have stopped growing, and the snapshot has been unchanged for several readings
- Sample score (70%): ready samples count fully, pending samples count as 0.35, missing samples count as 0
- If the set has no observed samples, the sample score is 100% once the scan is complete
- The first snapshot after a set opens is capped at **25%**. While Live is busy, a dialog is open, or the snapshot is still changing, the estimate stays at **40% or below**
- The estimate stays at **99% or below** until the snapshot is stable and every observed sample is ready
- Missing samples keep the estimate below 100% even after the set looks settled
- Repeated uses of the same file count once

The window always says the number is an estimate.

## Known limits

- Not verified against a real Live session in the environment that built this tool. Syntax, snapshot walking against fake Live objects, and the percentage logic were tested with fixtures.
- The Live Python API is unofficial. Ableton does not document or support third-party Remote Scripts.
- Sampler, Impulse, and third-party plugins can hide samples the walker cannot see. Those files do not enter the estimate.
- Max for Live devices are not required and are not used.
- A custom User Library path must be passed to the installer.
- Cloud placeholders (for example iCloud files that are not downloaded) may look present on disk while Live still treats them as offline.
- Very large sets can truncate a scan. The companion then refuses to call the set fully ready.
- Plugin load time is invisible. A set can show a high estimate while a plugin is still starting.
- Live may freeze the script during set open. Silence is treated as “Live busy”, not as 100%.
- The companion needs Python 3. Live’s own embedded Python is used only by the Remote Script.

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
