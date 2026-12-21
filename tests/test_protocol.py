# -*- coding: utf-8 -*-
from __future__ import absolute_import, unicode_literals

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "LoadWatcher")
if SCRIPT not in sys.path:
    sys.path.insert(0, SCRIPT)

from protocol import LineBuffer, decode_message, encode_message  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
