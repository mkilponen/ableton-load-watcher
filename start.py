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

from watch import force_terminal_if_tk_too_old, main

if __name__ == "__main__":
    # Check Tk before the companion opens any window, including the installed copy.
    sys.argv[1:] = force_terminal_if_tk_too_old(sys.argv[1:])
    raise SystemExit(main())
