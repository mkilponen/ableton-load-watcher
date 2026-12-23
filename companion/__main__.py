# -*- coding: utf-8 -*-
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from watch import force_terminal_if_tk_too_old, main

if __name__ == "__main__":
    sys.argv[1:] = force_terminal_if_tk_too_old(sys.argv[1:])
    raise SystemExit(main())
