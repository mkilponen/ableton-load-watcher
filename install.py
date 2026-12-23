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
COPY_NAMES = (
    "LoadWatcher",
    "companion",
    "start.py",
    "start",
    "next.py",
    "next",
    "projects.json",
    "install.py",
    "README.md",
)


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
    start_cmd = os.path.join(app_dir, "start")
    if os.path.isfile(start_cmd):
        os.chmod(start_cmd, 0o755)
    next_cmd = os.path.join(app_dir, "next")
    if os.path.isfile(next_cmd):
        os.chmod(next_cmd, 0o755)
    data_projects = os.path.join(dest, "projects.json")
    sample_projects = os.path.join(ROOT, "projects.json")
    if os.path.isfile(sample_projects) and not os.path.isfile(data_projects):
        shutil.copy2(sample_projects, data_projects)
    return app_dir


PATH_MARK_START = "# >>> Ableton Load Watcher >>>"
PATH_MARK_END = "# <<< Ableton Load Watcher <<<"


def path_bin_dirs():
    home = os.path.expanduser("~")
    dirs = [os.path.join(home, ".local", "bin")]
    home_bin = os.path.join(home, "bin")
    if os.path.isdir(home_bin):
        dirs.append(home_bin)
    path_parts = os.environ.get("PATH", "").split(os.pathsep)
    for part in path_parts:
        if part and os.path.isdir(part) and os.access(part, os.W_OK) and part not in dirs:
            # Only add user-writable PATH dirs; never try to write system bins.
            if part.startswith(home):
                dirs.append(part)
    return dirs


def shell_rc_files():
    home = os.path.expanduser("~")
    names = [".zshrc", ".zprofile", ".bashrc", ".bash_profile"]
    paths = [os.path.join(home, name) for name in names]
    # macOS Terminal opens a login zsh. Create the files a new window will read.
    if sys.platform == "darwin":
        for name in (".zshrc", ".zprofile"):
            path = os.path.join(home, name)
            if path not in paths:
                paths.append(path)
    return paths


def ensure_dir_on_shell_path(bin_dir):
    block = '%s\nexport PATH="%s:$PATH"\n%s\n' % (
        PATH_MARK_START,
        bin_dir,
        PATH_MARK_END,
    )
    updated = []
    for path in shell_rc_files():
        existing = ""
        if os.path.isfile(path):
            with open(path, "r") as handle:
                existing = handle.read()
        if PATH_MARK_START in existing and bin_dir in existing:
            updated.append(path)
            continue
        if PATH_MARK_START in existing and PATH_MARK_END in existing:
            before = existing.split(PATH_MARK_START)[0]
            after = existing.split(PATH_MARK_END, 1)[1]
            if after.startswith("\n"):
                after = after[1:]
            existing = before + after
        with open(path, "w") as handle:
            if existing and not existing.endswith("\n"):
                existing += "\n"
            handle.write(existing + block)
        updated.append(path)
    return updated


def write_path_commands(app_dir):
    written = []
    data_dir = companion_data_dir()
    commands = ("start", "next")
    folders = [data_dir]
    if not sys.platform.startswith("win"):
        for folder in path_bin_dirs():
            if not os.path.isdir(folder):
                os.makedirs(folder)
            folders.append(folder)
    for name in commands:
        source = os.path.join(ROOT, name)
        if not os.path.isfile(source):
            continue
        targets = [os.path.join(folder, name) for folder in folders]
        for target in targets:
            shutil.copy2(source, target)
            os.chmod(target, 0o755)
            written.append(target)
    # Application Support is not on the default macOS PATH. Add it for new shells.
    for rc_path in ensure_dir_on_shell_path(data_dir):
        written.append(rc_path)
    return written


def write_launchers(app_dir):
    data_dir = companion_data_dir()
    python = sys.executable
    start_py = os.path.join(app_dir, "start.py")
    written = []
    written.extend(write_path_commands(app_dir))
    if sys.platform == "darwin":
        command_path = os.path.join(data_dir, "start-load-watcher.command")
        with open(command_path, "w") as handle:
            handle.write("#!/bin/bash\n")
            handle.write("set -euo pipefail\n")
            handle.write('cd "%s"\n' % app_dir)
            handle.write('exec python3 "%s" "$@"\n' % start_py)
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
    print("  5. Open a new Terminal, then start the companion:")
    print("       start")
    print("     or open the window:")
    print("       start window")
    print("     From this folder you can also run ./start and ./start window.")
    print("     After the watcher is running, open the next project with:")
    print("       next")
    print("     From this folder you can also run ./next.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
