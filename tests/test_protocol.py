# -*- coding: utf-8 -*-
from __future__ import absolute_import, unicode_literals

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "LoadWatcher")
if SCRIPT in sys.path:
    sys.path.remove(SCRIPT)
sys.path.insert(0, SCRIPT)

from protocol import (  # noqa: E402
    MAX_MESSAGE_BYTES,
    LineBuffer,
    decode_message,
    encode_message,
)


class ProtocolTests(unittest.TestCase):
    def test_round_trip(self):
        payload = {"type": "snapshot", "v": 1, "song": {"name": "A"}}
        encoded = encode_message(payload)
        self.assertTrue(encoded.endswith(b"\n"))
        self.assertEqual(decode_message(encoded), payload)

    def test_line_buffer_splits_chunks(self):
        buf = LineBuffer()
        first = encode_message({"n": 1})
        second = encode_message({"n": 2})
        joined = first + second
        self.assertEqual(buf.feed(joined[:5]), [])
        messages = buf.feed(joined[5:])
        self.assertEqual(messages, [{"n": 1}, {"n": 2}])

    def test_invalid_json_is_isolated(self):
        buf = LineBuffer()
        payload = encode_message({"n": 2})
        messages = buf.feed(b"{not json\n" + payload)
        self.assertEqual(messages, [{"n": 2}])
        self.assertEqual(buf.errors, 1)

    def test_oversized_message_is_rejected(self):
        buf = LineBuffer(max_bytes=32)
        with self.assertRaises(ValueError):
            buf.feed(b"x" * 40)
        self.assertEqual(buf.errors, 1)

    def test_default_size_limit_is_large_enough_for_snapshots(self):
        self.assertGreaterEqual(MAX_MESSAGE_BYTES, 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
