# -*- coding: utf-8 -*-
"""Install and runtime paths for macOS and Windows."""

from __future__ import absolute_import, unicode_literals

import os
import sys


SCRIPT_FOLDER_NAME = "LoadWatcher"
APP_FOLDER_NAME = "AbletonLoadWatcher"


def home_dir():
    return os.path.expanduser("~")


def default_user_library(platform=None):
    platform = platform or sys.platform
    home = home_dir()
    if platform == "darwin":
        return os.path.join(home, "Music", "Ableton", "User Library")
    if platform.startswith("win"):
        documents = os.path.join(home, "Documents", "Ableton", "User Library")
        music = os.path.join(home, "Music", "Ableton", "User Library")
        if os.path.isdir(documents):
            return documents
        if os.path.isdir(music):
            return music
        return documents
    return os.path.join(home, "Ableton", "User Library")


def remote_scripts_dir(user_library=None, platform=None):
    library = user_library or default_user_library(platform)
    return os.path.join(library, "Remote Scripts")


def installed_script_dir(user_library=None, platform=None):
    return os.path.join(remote_scripts_dir(user_library, platform), SCRIPT_FOLDER_NAME)


def companion_data_dir(platform=None):
    platform = platform or sys.platform
    home = home_dir()
    if platform == "darwin":
        return os.path.join(home, "Library", "Application Support", APP_FOLDER_NAME)
    if platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
        return os.path.join(base, APP_FOLDER_NAME)
    return os.path.join(home, ".local", "share", APP_FOLDER_NAME)


def status_path(platform=None):
    return os.path.join(companion_data_dir(platform), "status.json")


def pid_path(platform=None):
    return os.path.join(companion_data_dir(platform), "companion.pid")


def log_path(platform=None):
    return os.path.join(companion_data_dir(platform), "companion.log")


def stamp_path(platform=None):
    return os.path.join(companion_data_dir(platform), "watcher.stamp")
