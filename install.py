#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Install the LoadWatcher Remote Script and companion files."""

from __future__ import absolute_import, print_function, unicode_literals

import argparse
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.join(ROOT, "companion")
if COMPANION not in sys.path:
    sys.path.insert(0, COMPANION)

from paths import (  # noqa: E402
    companion_data_dir,
    default_user_library,
    installed_script_dir,
    remote_scripts_dir,
)

SCRIPT_SRC = os.path.join(ROOT, "LoadWatcher")
COPY_NAMES = ("LoadWatcher", "companion", "start.py", "install.py", "README.md")


def copy_tree(src, dst):
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def install_script(user_library):
    dest_root = remote_scripts_dir(user_library)
    if not os.path.isdir(dest_root):
        os.makedirs(dest_root)
    dest = installed_script_dir(user_library)
    copy_tree(SCRIPT_SRC, dest)
    return dest


def install_companion():
    dest = companion_data_dir()
    if not os.path.isdir(dest):
        os.makedirs(dest)
    app_dir = os.path.join(dest, "app")
    if os.path.isdir(app_dir):
        shutil.rmtree(app_dir)
    os.makedirs(app_dir)
    for name in COPY_NAMES:
        src = os.path.join(ROOT, name)
        target = os.path.join(app_dir, name)
        if os.path.isdir(src):
            copy_tree(src, target)
        elif os.path.isfile(src):
            shutil.copy2(src, target)
    return app_dir


def write_launchers(app_dir):
    data_dir = companion_data_dir()
    python = sys.executable
    start_py = os.path.join(app_dir, "start.py")
    written = []
    if sys.platform == "darwin":
        command_path = os.path.join(data_dir, "start-load-watcher.command")
        with open(command_path, "w") as handle:
            handle.write("#!/bin/bash\n")
            handle.write("set -euo pipefail\n")
            handle.write('cd "%s"\n' % app_dir)
            handle.write('PY="%s"\n' % python)
            handle.write('START="%s"\n' % start_py)
            handle.write(
                'TK="$("$PY" -c \'import tkinter; print(tkinter.TkVersion)\' 2>/dev/null || true)"\n'
            )
            handle.write('HEADLESS=0\n')
            handle.write('if [ -z "$TK" ]; then\n')
            handle.write("  HEADLESS=1\n")
            handle.write("else\n")
            handle.write(
                '  HEADLESS="$("$PY" -c \'import sys; v=float(sys.argv[1]); print(1 if v < 8.6 else 0)\' "$TK")"\n'
            )
            handle.write("fi\n")
            handle.write('if [ "$HEADLESS" = "1" ]; then\n')
            handle.write('  echo "Tk ${TK:-missing} cannot draw the estimate window on macOS."\n')
            handle.write('  echo "Python: $PY"\n')
            handle.write('  echo "Not opening a window. Showing the estimate in this terminal."\n')
            handle.write('  exec "$PY" "$START" --headless "$@"\n')
            handle.write("fi\n")
            handle.write('exec "$PY" "$START" "$@"\n')
        os.chmod(command_path, 0o755)
        written.append(command_path)
    elif sys.platform.startswith("win"):
        bat_path = os.path.join(data_dir, "start-load-watcher.bat")
        with open(bat_path, "w") as handle:
            handle.write("@echo off\r\n")
            handle.write('cd /d "%s"\r\n' % app_dir)
            handle.write('"%s" "%s" %%*\r\n' % (python, start_py))
        written.append(bat_path)
        background = os.path.join(data_dir, "start-load-watcher-background.bat")
        pythonw = python.replace("python.exe", "pythonw.exe")
        if not os.path.isfile(pythonw):
            pythonw = python
        with open(background, "w") as handle:
            handle.write("@echo off\r\n")
            handle.write('cd /d "%s"\r\n' % app_dir)
            handle.write('start "" "%s" "%s" --background --headless\r\n' % (pythonw, start_py))
        written.append(background)
    else:
        sh_path = os.path.join(data_dir, "start-load-watcher.sh")
        with open(sh_path, "w") as handle:
            handle.write("#!/bin/sh\n")
            handle.write('cd "%s"\n' % app_dir)
            handle.write('"%s" "%s" "$@"\n' % (python, start_py))
        os.chmod(sh_path, 0o755)
        written.append(sh_path)
    return written


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Install Ableton Load Watcher.")
    parser.add_argument(
        "--user-library",
        help="Path to Ableton User Library if it is not in the default location.",
    )
    parser.add_argument(
        "--skip-companion-copy",
        action="store_true",
        help="Only install the Remote Script.",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv if argv is not None else sys.argv[1:])
    user_library = args.user_library or default_user_library()
    print("User Library: %s" % user_library)
    script_dest = install_script(user_library)
    print("Remote Script installed to: %s" % script_dest)
    app_dir = ROOT
    if not args.skip_companion_copy:
        app_dir = install_companion()
        print("Companion installed to: %s" % app_dir)
        for launcher in write_launchers(app_dir):
            print("Launcher: %s" % launcher)
    print("")
    print("Next:")
    print("  1. Restart Ableton Live.")
    print("  2. Open Settings / Preferences -> Link, Tempo & MIDI.")
    print("  3. In a free Control Surface row, choose LoadWatcher.")
    print("  4. Leave Input and Output set to None.")
    launcher = "python" if sys.platform.startswith("win") else "python3"
    print("  5. Start the companion:")
    print('       %s "%s"' % (launcher, os.path.join(app_dir, "start.py")))
    print("     or, to leave it in the background:")
    print('       %s "%s" --background' % (launcher, os.path.join(app_dir, "start.py")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
