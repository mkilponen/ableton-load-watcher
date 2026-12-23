#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ask the running watcher to open the next Live Set in projects.json."""

from __future__ import absolute_import, print_function, unicode_literals

import os
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
COMPANION = os.path.join(HERE, "companion")
if COMPANION not in sys.path:
    sys.path.insert(0, COMPANION)

from playlist import (  # noqa: E402
    CONTROL_HOST,
    CONTROL_PORT,
    NEXT_REPLY_TIMEOUT,
    companion_code_stamp,
)
from protocol import encode_message, LineBuffer  # noqa: E402


def request_reply(payload, host=CONTROL_HOST, port=CONTROL_PORT, timeout=NEXT_REPLY_TIMEOUT):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((host, port))
        sock.sendall(encode_message(payload))
        buf = LineBuffer()
        while True:
            data = sock.recv(4096)
            if not data:
                break
            messages = buf.feed(data)
            if messages:
                return messages[0]
        raise RuntimeError("watcher closed the control connection")
    finally:
        try:
            sock.close()
        except Exception:
            pass


def watcher_listening(host=CONTROL_HOST, port=CONTROL_PORT):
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


def request_next(host=CONTROL_HOST, port=CONTROL_PORT, timeout=NEXT_REPLY_TIMEOUT):
    if not watcher_listening(host, port):
        raise RuntimeError("not-running")
    try:
        hello = request_reply(
            {"cmd": "hello_control"},
            host=host,
            port=port,
            timeout=3.0,
        )
    except Exception:
        raise RuntimeError("stale-watcher")
    expected = companion_code_stamp(COMPANION)
    if not hello.get("ok") or hello.get("stamp") != expected:
        raise RuntimeError("stale-watcher")
    return request_reply({"cmd": "next"}, host=host, port=port, timeout=timeout)


def main(argv=None):
    try:
        reply = request_next()
    except RuntimeError as exc:
        if str(exc) == "stale-watcher":
            print("The running watcher is old. Stop it, then run ./start again.")
            return 1
        print("The watcher is not running. Start it with ./start first.")
        return 1
    except Exception:
        print("The watcher is not running. Start it with ./start first.")
        return 1
    if not reply.get("ok"):
        print(reply.get("error") or "Could not open the next project.")
        return 1
    print(reply.get("path") or "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
