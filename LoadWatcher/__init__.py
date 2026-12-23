# -*- coding: utf-8 -*-
"""Ableton Live MIDI Remote Script: observe the open set and report it.

Live loads this package when LoadWatcher is chosen as a Control Surface.
The script reads the Live Object Model and sends snapshots to the companion
on localhost. When the companion reports the estimate done, the script fires
Session View scene index 1 once for that set.
"""

from __future__ import absolute_import, print_function, unicode_literals

import errno
import socket
import sys
import time
import traceback

from .protocol import (
    CAPABILITIES,
    DEFAULT_HOST,
    DEFAULT_PORT,
    PROTOCOL_VERSION,
    SCRIPT_VERSION,
    LineBuffer,
    encode_message,
)
from .playback import fire_ready_scene
from .snapshot import collect_snapshot

try:
    from _Framework.ControlSurface import ControlSurface
except ImportError:  # pragma: no cover - only happens outside Live
    ControlSurface = object


SNAPSHOT_EVERY_TICKS = 4
SNAPSHOT_STABLE_TICKS = 16
STABLE_BEFORE_SLOWDOWN = 4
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
        self.hello_ok = False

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
        self._seq = 0
        self._stable_snapshots = 0
        self._last_publish_tick = 0
        self._fired_for = None
        self._counters = {
            "snapshots_generated": 0,
            "snapshots_transmitted": 0,
            "snapshots_skipped": 0,
            "client_disconnects": 0,
            "protocol_errors": 0,
        }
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
            if self._clients and self._should_publish():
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
                self._drop_client(client)
                continue
            if not data:
                self._drop_client(client)
                continue
            try:
                messages = client.inbox.feed(data)
            except Exception:
                self._counters["protocol_errors"] += 1
                self._drop_client(client)
                continue
            if client.inbox.errors:
                self._counters["protocol_errors"] += client.inbox.errors
                client.inbox.errors = 0
            drop = False
            for message in messages:
                cmd = message.get("cmd")
                if cmd == "hello":
                    version = message.get("v", PROTOCOL_VERSION)
                    if version != PROTOCOL_VERSION:
                        self._counters["protocol_errors"] += 1
                        client.outbox += encode_message(
                            {
                                "type": "error",
                                "v": PROTOCOL_VERSION,
                                "error": "unsupported protocol version",
                            }
                        )
                    else:
                        client.hello_ok = True
                        client.outbox += encode_message(
                            {
                                "type": "hello",
                                "v": PROTOCOL_VERSION,
                                "script": "LoadWatcher",
                                "script_version": SCRIPT_VERSION,
                                "capabilities": list(CAPABILITIES),
                            }
                        )
                elif cmd == "goodbye":
                    drop = True
                    break
                elif cmd == "fire_scene":
                    self._handle_fire_scene(client, message)
            if drop:
                self._drop_client(client)
                continue
            alive.append(client)
        self._clients = alive

    def _handle_fire_scene(self, client, message):
        if not client.hello_ok:
            self._counters["protocol_errors"] += 1
            return
        scene_index = message.get("scene", 1)
        try:
            scene_index = int(scene_index)
        except (TypeError, ValueError):
            scene_index = 1
        if scene_index != 1:
            # Only the second Session View row is armed by this companion.
            return
        song = None
        try:
            song = self.song()
        except Exception:
            song = None
        self._fired_for, fired = fire_ready_scene(song, self._fired_for, scene_index)
        if fired:
            self.log_message("LoadWatcher: fired scene index 1")

    def _drop_client(self, client):
        self._counters["client_disconnects"] += 1
        client.close()

    def _snapshot_interval(self):
        if self._stable_snapshots >= STABLE_BEFORE_SLOWDOWN:
            return SNAPSHOT_STABLE_TICKS
        return SNAPSHOT_EVERY_TICKS

    def _should_publish(self):
        if self._last_snapshot is None:
            return True
        return (self._tick_count - self._last_publish_tick) >= self._snapshot_interval()

    def _content_key(self, snapshot):
        song = snapshot.get("song") or {}
        scan = snapshot.get("scan") or {}
        samples = snapshot.get("samples") or []
        sample_bits = []
        for sample in samples:
            sample_bits.append(
                (
                    sample.get("path"),
                    sample.get("length"),
                    sample.get("kind"),
                )
            )
        return (
            song.get("file_path"),
            song.get("name"),
            song.get("track_count"),
            song.get("session_clips"),
            song.get("arrangement_clips"),
            song.get("audio_clips"),
            snapshot.get("dialog_message"),
            bool(scan.get("complete", True)),
            tuple(sample_bits),
        )

    def _publish_snapshot(self):
        song = self.song()
        application = None
        try:
            application = self.application()
        except Exception:
            application = None
        snapshot = collect_snapshot(song, application, tick=self._tick_count)
        self._seq += 1
        snapshot["seq"] = self._seq
        snapshot["timestamp"] = time.time()
        snapshot["monotonic"] = time.monotonic()
        if self._last_snapshot is not None and self._content_key(
            snapshot
        ) == self._content_key(self._last_snapshot):
            self._stable_snapshots += 1
        else:
            self._stable_snapshots = 0
        self._counters["snapshots_generated"] += 1
        snapshot["counters"] = dict(self._counters)
        self._last_snapshot = snapshot
        self._last_publish_tick = self._tick_count
        payload = encode_message(snapshot)
        for client in self._clients:
            # Do not replace a partially sent message: that would break the
            # newline framing. Skip this snapshot if the companion is behind.
            if not client.outbox:
                client.outbox += payload
                self._counters["snapshots_transmitted"] += 1
            else:
                self._counters["snapshots_skipped"] += 1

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
                self._drop_client(client)
                continue
            if sent <= 0:
                self._drop_client(client)
                continue
            client.outbox = client.outbox[sent:]
            alive.append(client)
        self._clients = alive


def create_instance(c_instance):
    return LoadWatcher(c_instance)
