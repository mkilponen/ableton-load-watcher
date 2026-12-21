# -*- coding: utf-8 -*-
"""Talk to a fake LoadWatcher socket. This does not start Ableton Live."""

from __future__ import absolute_import, unicode_literals

import os
import socket
import sys
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPANION = os.path.join(ROOT, "companion")
SCRIPT = os.path.join(ROOT, "LoadWatcher")
for path in (COMPANION, SCRIPT):
    if path not in sys.path:
        sys.path.insert(0, path)

from protocol import encode_message  # noqa: E402
from snapshot import collect_snapshot  # noqa: E402
from watch import WatchClient  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fakes import FakeApp, Obj, audio_clip, slot, track  # noqa: E402


def _serve_once(sock, snapshot):
    conn, _addr = sock.accept()
    try:
        conn.recv(4096)
        conn.sendall(encode_message(snapshot))
        time.sleep(0.2)
    finally:
        conn.close()


class LoopbackTests(unittest.TestCase):
    def test_companion_reads_snapshot_from_localhost(self):
        song = Obj(
            name="Loop",
            file_path="/tmp/Loop.als",
            tracks=[track("Audio", slots=[slot(audio_clip("Kick", "/tmp/kick.wav", 10))])],
            return_tracks=[],
            master_track=None,
            scenes=[],
        )
        snapshot = collect_snapshot(song, FakeApp(), tick=1)
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        thread = threading.Thread(target=_serve_once, args=(server, snapshot))
        thread.daemon = True
        thread.start()
        client = WatchClient("127.0.0.1", port)
        self.assertTrue(client.connect())
        got = None
        deadline = time.time() + 2.0
        while time.time() < deadline and got is None:
            got = client.poll()
            time.sleep(0.05)
        client.close()
        server.close()
        thread.join(1.0)
        self.assertIsNotNone(got)
        self.assertEqual(got["song"]["name"], "Loop")
        self.assertEqual(got["samples"][0]["path"], "/tmp/kick.wav")


if __name__ == "__main__":
    unittest.main()
