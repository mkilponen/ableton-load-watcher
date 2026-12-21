# -*- coding: utf-8 -*-
"""Ableton Live MIDI Remote Script: observe the open set and report it.

Live loads this package when LoadWatcher is chosen as a Control Surface.
The script does not change the set. It only reads the Live Object Model
and sends snapshots to the companion on localhost.
"""

from __future__ import absolute_import, print_function, unicode_literals

import errno
import socket
import sys
import traceback

from .protocol import DEFAULT_HOST, DEFAULT_PORT, PROTOCOL_VERSION, LineBuffer, encode_message
from .snapshot import collect_snapshot

try:
    from _Framework.ControlSurface import ControlSurface
except ImportError:  # pragma: no cover - only happens outside Live
    ControlSurface = object


SNAPSHOT_EVERY_TICKS = 4
MAX_CLIENTS = 4


def _would_block(exc):
    err = getattr(exc, "errno", None)
    if err in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EINTR):
        return True
    return isinstance(exc, (socket.timeout, BlockingIOError))


class _Client(object):
    def __init__(self, sock):
        self.sock = sock
        self.outbox = b""
        self.inbox = LineBuffer()

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


class LoadWatcher(ControlSurface):
    """Control surface that publishes set snapshots over localhost TCP."""

    def __init__(self, c_instance):
        ControlSurface.__init__(self, c_instance)
        self._tick_count = 0
        self._clients = []
        self._listen = None
        self._last_snapshot = None
        self._start_server()
        self.log_message(
            "LoadWatcher: starting on %s:%s with Python %s"
            % (DEFAULT_HOST, DEFAULT_PORT, sys.version)
        )
        self.show_message("LoadWatcher ready")
        self.schedule_message(1, self._tick)

    def disconnect(self):
        self._stop_server()
        try:
            ControlSurface.disconnect(self)
        except Exception:
            pass

    def _start_server(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((DEFAULT_HOST, DEFAULT_PORT))
        sock.listen(MAX_CLIENTS)
        sock.setblocking(False)
        self._listen = sock

    def _stop_server(self):
        for client in self._clients:
            client.close()
        self._clients = []
        if self._listen is not None:
            try:
                self._listen.close()
            except Exception:
                pass
            self._listen = None

    def _tick(self):
        self._tick_count += 1
        try:
            self._accept_clients()
            self._read_clients()
            if self._clients and (
                self._last_snapshot is None
                or self._tick_count % SNAPSHOT_EVERY_TICKS == 0
            ):
                self._publish_snapshot()
            self._flush_clients()
        except Exception:
            self.log_message("LoadWatcher tick error:\n%s" % traceback.format_exc())
        try:
            self.schedule_message(1, self._tick)
        except Exception:
            pass

    def _accept_clients(self):
        if self._listen is None:
            return
        while len(self._clients) < MAX_CLIENTS:
            try:
                conn, _addr = self._listen.accept()
            except Exception as exc:
                if _would_block(exc):
                    return
                raise
            conn.setblocking(False)
            self._clients.append(_Client(conn))
            if self._last_snapshot is not None:
                self._clients[-1].outbox += encode_message(self._last_snapshot)

    def _read_clients(self):
        alive = []
        for client in self._clients:
            try:
                data = client.sock.recv(4096)
            except Exception as exc:
                if _would_block(exc):
                    alive.append(client)
                    continue
                client.close()
                continue
            if not data:
                client.close()
                continue
            try:
                messages = client.inbox.feed(data)
            except Exception:
                client.close()
                continue
            for message in messages:
                if message.get("cmd") == "hello":
                    client.outbox += encode_message(
                        {
                            "type": "hello",
                            "v": PROTOCOL_VERSION,
                            "script": "LoadWatcher",
                        }
                    )
            alive.append(client)
        self._clients = alive

    def _publish_snapshot(self):
        song = self.song()
        application = None
        try:
            application = self.application()
        except Exception:
            application = None
        snapshot = collect_snapshot(song, application, tick=self._tick_count)
        self._last_snapshot = snapshot
        payload = encode_message(snapshot)
        for client in self._clients:
            # Do not replace a partially sent message: that would break the
            # newline framing. Skip this snapshot if the companion is behind.
            if not client.outbox:
                client.outbox += payload

    def _flush_clients(self):
        alive = []
        for client in self._clients:
            if not client.outbox:
                alive.append(client)
                continue
            try:
                sent = client.sock.send(client.outbox)
            except Exception as exc:
                if _would_block(exc):
                    alive.append(client)
                    continue
                client.close()
                continue
            if sent <= 0:
                client.close()
                continue
            client.outbox = client.outbox[sent:]
            alive.append(client)
        self._clients = alive


def create_instance(c_instance):
    return LoadWatcher(c_instance)
