#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Start the load-watcher companion. One command after install."""

from __future__ import absolute_import, print_function

import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.join(ROOT, "companion")
if COMPANION not in sys.path:
    sys.path.insert(0, COMPANION)

import socket

from playlist import CONTROL_HOST, CONTROL_PORT
from watch import force_terminal_if_tk_too_old, main


def watcher_already_running(host=CONTROL_HOST, port=CONTROL_PORT):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.3)
    try:
        sock.connect((host, port))
        return True
    except Exception:
        return False
    finally:
        try:
            sock.close()
        except Exception:
            pass


if __name__ == "__main__":
    # Check Tk before the companion opens any window, including the installed copy.
    sys.argv[1:] = force_terminal_if_tk_too_old(sys.argv[1:])
    if watcher_already_running() and "--once" not in sys.argv[1:]:
        print("A watcher is already running. Stop it, then run ./start again.")
        raise SystemExit(1)
    raise SystemExit(main())
