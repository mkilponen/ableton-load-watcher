# -*- coding: utf-8 -*-
"""Shared wire format for LoadWatcher.

Copied into the Remote Script package and imported by the companion.
Keep this module compatible with Live 11's embedded Python 3.7.
"""

from __future__ import absolute_import, unicode_literals

import json

PROTOCOL_VERSION = 1
SCRIPT_VERSION = "1.1.0"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18765
MAX_MESSAGE_BYTES = 8 * 1024 * 1024
CAPABILITIES = ("snapshots", "status", "goodbye", "fire_scene")


def encode_message(payload):
    """Return one newline-delimited JSON object as UTF-8 bytes."""
    text = json.dumps(payload, separators=(",", ":"), ensure_ascii=True)
    return (text + "\n").encode("utf-8")


def decode_message(line):
    """Parse one newline-delimited JSON object. Raises ValueError on bad input."""
    if isinstance(line, bytes):
        line = line.decode("utf-8")
    line = line.strip()
    if not line:
        raise ValueError("empty message")
    payload = json.loads(line)
    if not isinstance(payload, dict):
        raise ValueError("message must be a JSON object")
    return payload


class LineBuffer(object):
    """Accumulate TCP bytes and yield complete JSON objects."""

    def __init__(self, max_bytes=MAX_MESSAGE_BYTES):
        self._buf = b""
        self._max_bytes = max_bytes
        self.errors = 0

    def feed(self, data):
        if not data:
            return []
        self._buf += data
        if len(self._buf) > self._max_bytes:
            self._buf = b""
            self.errors += 1
            raise ValueError("message exceeded size limit")
        messages = []
        while True:
            index = self._buf.find(b"\n")
            if index < 0:
                break
            line = self._buf[:index]
            self._buf = self._buf[index + 1 :]
            if line.strip():
                try:
                    messages.append(decode_message(line))
                except ValueError:
                    # Keep later complete lines. One bad object must not drop the stream.
                    self.errors += 1
        return messages
