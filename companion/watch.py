#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Leave this running beside Ableton Live. It shows an estimated load percentage."""

from __future__ import absolute_import, print_function, unicode_literals

import argparse
import errno
import json
import os
import socket
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from estimate import LoadEstimator  # noqa: E402
from paths import companion_data_dir, log_path, pid_path, stamp_path, status_path  # noqa: E402
from playlist import (  # noqa: E402
    CONTROL_HOST,
    CONTROL_PORT,
    advance_playlist,
    companion_code_stamp,
    find_projects_config,
    playlist_state_path,
)
from trigger import READY_SCENE_INDEX, ReadySceneTrigger  # noqa: E402
from protocol import (  # noqa: E402
    CAPABILITIES,
    DEFAULT_HOST,
    DEFAULT_PORT,
    PROTOCOL_VERSION,
    LineBuffer,
    encode_message,
)

POLL_SECONDS = 0.25
CONNECT_TIMEOUT = 0.6
MIN_TK_VERSION = 8.6
MIN_CONTENT_SIZE = 50
COMPANION_VERSION = "1.1.0"
UNRESPONSIVE_SECONDS = 1.6
DISCONNECT_SECONDS = 8.0


def ensure_data_dir():
    path = companion_data_dir()
    if not os.path.isdir(path):
        os.makedirs(path)
    return path


def write_json(path, payload):
    tmp = path + ".tmp"
    with open(tmp, "w") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def append_log(message, level="INFO", **fields):
    ensure_data_dir()
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    parts = ["%s %s %s" % (stamp, level, message)]
    for key in sorted(fields):
        parts.append("%s=%s" % (key, fields[key]))
    with open(log_path(), "a") as handle:
        handle.write(" ".join(parts) + "\n")


class WatchClient(object):
    def __init__(self, host, port):
        self.host = host
        self.port = port
        self.sock = None
        self.buffer = LineBuffer()
        self.last_snapshot = None
        self.last_snapshot_at = None
        self.last_snapshot_mono = None
        self.connected = False
        self.connection_state = "disconnected"
        self.last_seq = None
        self.missed_snapshots = 0
        self.duplicate_snapshots = 0
        self.protocol_error = None
        self.hello = None
        self.session_changed = False

    def close(self):
        self.connected = False
        self.connection_state = "disconnected"
        if self.sock is not None:
            try:
                self.sock.sendall(encode_message({"cmd": "goodbye"}))
            except Exception:
                pass
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None
        self.buffer = LineBuffer()

    def connect(self):
        self.close()
        self.connection_state = "connecting"
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(CONNECT_TIMEOUT)
        try:
            sock.connect((self.host, self.port))
            sock.sendall(
                encode_message(
                    {
                        "cmd": "hello",
                        "v": PROTOCOL_VERSION,
                        "client": "LoadWatcher Companion",
                        "client_version": COMPANION_VERSION,
                        "capabilities": list(CAPABILITIES),
                    }
                )
            )
            sock.settimeout(0.05)
        except Exception:
            try:
                sock.close()
            except Exception:
                pass
            self.connection_state = "disconnected"
            return False
        self.sock = sock
        self.connected = True
        self.connection_state = "waiting_for_snapshot"
        self.protocol_error = None
        return True

    def poll(self):
        if self.sock is None:
            return None
        try:
            data = self.sock.recv(65536)
        except socket.timeout:
            return None
        except Exception:
            self.close()
            return None
        if not data:
            self.close()
            return None
        try:
            messages = self.buffer.feed(data)
        except Exception:
            self.protocol_error = "oversized message"
            self.connection_state = "protocol_error"
            self.close()
            return None
        if self.buffer.errors:
            self.protocol_error = "invalid JSON"
            self.buffer.errors = 0
        snapshot = None
        for message in messages:
            kind = message.get("type")
            if kind == "hello":
                self.hello = message
            elif kind == "error":
                self.protocol_error = message.get("error") or "protocol error"
                self.connection_state = "protocol_error"
            elif kind == "snapshot":
                snapshot = self._accept_snapshot(message)
        if snapshot is not None:
            self.last_snapshot = snapshot
            self.last_snapshot_at = time.time()
            self.last_snapshot_mono = time.monotonic()
            if self.connection_state != "protocol_error":
                self.connection_state = "receiving"
        return snapshot

    def _accept_snapshot(self, message):
        seq = message.get("seq")
        if seq is not None:
            try:
                seq = int(seq)
            except (TypeError, ValueError):
                seq = None
        if seq is not None and self.last_seq is not None:
            if seq == self.last_seq:
                self.duplicate_snapshots += 1
                return None
            if seq < self.last_seq:
                self.session_changed = True
                self.last_seq = None
            elif seq > self.last_seq + 1:
                self.missed_snapshots += seq - self.last_seq - 1
        if seq is not None:
            self.last_seq = seq
        return message

    def request_fire_scene(self, scene_index=READY_SCENE_INDEX):
        if self.sock is None:
            return False
        try:
            self.sock.sendall(
                encode_message({"cmd": "fire_scene", "scene": int(scene_index)})
            )
            return True
        except Exception:
            self.close()
            return False


def gui_environment_text(tk_version=None):
    lines = [
        "Python: %s" % sys.executable,
        "Script: %s" % os.path.abspath(__file__),
    ]
    if tk_version is not None:
        lines.append("Tk: %s" % tk_version)
    return "\n".join(lines)


def read_tk_version():
    try:
        import tkinter as tk
    except ImportError:
        return None
    return getattr(tk, "TkVersion", None)


def force_terminal_if_tk_too_old(argv):
    """On macOS, refuse a GUI when Tk is older than 8.6. Never open a blank window."""
    argv = list(argv)
    if "--headless" in argv or "--background" in argv or "--once" in argv:
        return argv
    tk_version = read_tk_version()
    reason = unusable_tk_reason(sys.platform, tk_version)
    if not reason:
        return argv
    try:
        append_log(reason)
    except Exception:
        pass
    argv.append("--headless")
    return argv


def unusable_tk_reason(platform, tk_version):
    """Return why this Tk cannot draw the window, or None if it can be tried."""
    try:
        version = float(tk_version)
    except (TypeError, ValueError):
        return "Tk version %r is not usable." % (tk_version,)
    if platform == "darwin" and version < MIN_TK_VERSION:
        return (
            "This python3 is using Tk %s. macOS system Python ships Tk 8.5, "
            "which opens a window and then draws nothing. "
            "Use a python.org or Homebrew python3 with Tk 8.6 or newer."
            % tk_version
        )
    return None


def window_is_off_screen(x, y, width, height, screen_w, screen_h):
    if width <= 1 or height <= 1:
        return True
    if x + width <= 0 or y + height <= 0:
        return True
    if x >= screen_w or y >= screen_h:
        return True
    return False


def content_is_too_small(width, height):
    return width < MIN_CONTENT_SIZE or height < MIN_CONTENT_SIZE


def format_errors(result):
    """Return the current problems, or 'none' if there are none."""
    problems = []
    if not result.get("connected"):
        detail = result.get("detail") or ""
        if "Lost the connection" in detail:
            problems.append("Lost connection to Live")
        else:
            problems.append("Waiting for Live")
    else:
        status = result.get("status") or ""
        if status == "Live busy":
            problems.append("Live busy")
        elif status == "Live dialog":
            problems.append(result.get("dialog_message") or "Live dialog")
        elif status == "Scanning":
            problems.append("scan incomplete")
        counts = result.get("counts") or {}
        pending = int(counts.get("pending") or 0)
        if pending:
            problems.append("%s samples pending" % pending)
        unknown = int(counts.get("unknown") or 0)
        if unknown:
            problems.append("%s samples unknown" % unknown)
        if result.get("connection_state") == "protocol_error":
            problems.append("Protocol error")
        # Missing samples still affect the estimate, but names and missing-sample
        # messages stay out of the terminal and window line.
        if not problems and not result.get("fully_ready"):
            if status and status != "Samples missing":
                problems.append(status)
            elif not status:
                problems.append("still loading")
    if not problems:
        return "none"
    return "; ".join(problems)


def format_line(result):
    if result.get("percent") is None:
        percent = "--"
    else:
        percent = "%s%%" % result["percent"]
    return "LOADING STATUS %s %s" % (percent, format_errors(result))


class WatcherApp(object):
    def __init__(self, host, port, headless=False):
        self.client = WatchClient(host, port)
        self.estimator = LoadEstimator()
        self.scene_trigger = ReadySceneTrigger()
        self.headless = headless
        self.result = self.estimator.update(connected=False)
        self._stop = threading.Event()
        self._last_printed = None
        self._control = None
        self._control_clients = []

    def start_control(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((CONTROL_HOST, CONTROL_PORT))
        sock.listen(4)
        sock.setblocking(False)
        self._control = sock
        append_log("control listening", host=CONTROL_HOST, port=CONTROL_PORT)

    def stop_control(self):
        for client in self._control_clients:
            try:
                client["sock"].close()
            except Exception:
                pass
        self._control_clients = []
        if self._control is not None:
            try:
                self._control.close()
            except Exception:
                pass
            self._control = None

    def stop(self):
        self._stop.set()
        self.client.close()
        self.stop_control()

    def _poll_control(self):
        if self._control is None:
            return
        while True:
            try:
                conn, _addr = self._control.accept()
            except Exception:
                break
            conn.setblocking(False)
            self._control_clients.append({"sock": conn, "buffer": LineBuffer()})
        alive = []
        for client in self._control_clients:
            sock = client["sock"]
            try:
                data = sock.recv(4096)
            except socket.timeout:
                alive.append(client)
                continue
            except Exception as exc:
                err = getattr(exc, "errno", None)
                if err in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EINTR) or isinstance(
                    exc, (socket.timeout, BlockingIOError)
                ):
                    alive.append(client)
                    continue
                try:
                    sock.close()
                except Exception:
                    pass
                continue
            if not data:
                try:
                    sock.close()
                except Exception:
                    pass
                continue
            try:
                messages = client["buffer"].feed(data)
            except Exception:
                try:
                    sock.close()
                except Exception:
                    pass
                continue
            reply = None
            for message in messages:
                if message.get("cmd") == "hello_control":
                    reply = {
                        "ok": True,
                        "stamp": companion_code_stamp(HERE),
                    }
                elif message.get("cmd") == "next":
                    reply = self._handle_next()
            if reply is not None:
                try:
                    sock.sendall(encode_message(reply))
                except Exception:
                    pass
                try:
                    sock.close()
                except Exception:
                    pass
                continue
            alive.append(client)
        self._control_clients = alive

    def _handle_next(self):
        config_path = find_projects_config(ROOT)
        if not config_path:
            return {"ok": False, "error": "projects.json was not found"}
        previous_path = None
        if self.client.last_snapshot is not None:
            song = self.client.last_snapshot.get("song") or {}
            previous_path = song.get("file_path") or ""

        def pump():
            if self.client.connected:
                self.client.poll()

        def song_path_reader():
            snapshot = self.client.last_snapshot
            if snapshot is None:
                return None
            song = snapshot.get("song") or {}
            return song.get("file_path") or ""

        try:
            result = advance_playlist(
                config_path,
                playlist_state_path(),
                previous_path=previous_path,
                song_path_reader=song_path_reader,
                pump=pump,
            )
        except Exception as exc:
            append_log("next failed: %s" % exc)
            return {"ok": False, "error": str(exc)}
        self.estimator.reset()
        self.scene_trigger.reset()
        append_log(
            "opened next project",
            path=result.get("path"),
            index=result.get("index"),
            method=result.get("method"),
            save_dialog=result.get("save_dialog"),
        )
        save_dialog = result.get("save_dialog") or ""
        if save_dialog not in ("clicked", "skipped"):
            append_log("save dialog click failed", seen=save_dialog)
        return result

    def step(self):
        self._poll_control()
        if not self.client.connected:
            self.client.connect()
        if self.client.connected:
            self.client.poll()
        seconds = None
        if self.client.last_snapshot_mono is not None:
            seconds = time.monotonic() - self.client.last_snapshot_mono
        connected = bool(self.client.connected and self.client.last_snapshot is not None)
        if connected and seconds is not None and seconds > DISCONNECT_SECONDS:
            connected = False
            self.client.connection_state = "disconnected"
        elif connected and seconds is not None and seconds > UNRESPONSIVE_SECONDS:
            self.client.connection_state = "unresponsive"
        elif self.client.connected and self.client.last_snapshot is None:
            self.client.connection_state = "waiting_for_snapshot"
        elif not self.client.connected and self.client.connection_state != "protocol_error":
            if self.client.last_snapshot is not None:
                self.client.connection_state = "disconnected"
            else:
                self.client.connection_state = "connecting"
        if self.client.session_changed:
            self.estimator.reset()
            self.scene_trigger.reset()
            self.client.session_changed = False
        self.result = self.estimator.update(
            snapshot=self.client.last_snapshot,
            connected=connected,
            seconds_since_snapshot=seconds,
        )
        self.result["connection_state"] = self.client.connection_state
        payload = dict(self.result)
        payload["updated_at"] = time.time()
        payload["host"] = self.client.host
        payload["port"] = self.client.port
        payload["connection_state"] = self.client.connection_state
        payload["missed_snapshots"] = self.client.missed_snapshots
        payload["duplicate_snapshots"] = self.client.duplicate_snapshots
        payload["protocol_error"] = self.client.protocol_error
        if self.client.last_snapshot is not None:
            payload["snapshot_seq"] = self.client.last_snapshot.get("seq")
            payload["script_counters"] = self.client.last_snapshot.get("counters")
        try:
            ensure_data_dir()
            write_json(status_path(), payload)
        except Exception as exc:
            append_log("status write failed: %s" % exc)
        self._maybe_request_ready_scene()
        return self.result

    def _maybe_request_ready_scene(self):
        if not self.scene_trigger.should_request(self.result):
            return
        if not self.client.connected:
            return
        if self.client.request_fire_scene(self.scene_trigger.scene_index):
            self.scene_trigger.mark_requested(self.result)
            try:
                append_log(
                    "requested scene fire",
                    scene=self.scene_trigger.scene_index,
                    song=self.result.get("song_name") or "",
                )
            except Exception:
                pass

    def run_headless(self):
        append_log("companion started", mode="headless")
        while not self._stop.is_set():
            result = self.step()
            line = format_line(result)
            if line != self._last_printed:
                print(line)
                sys.stdout.flush()
                self._last_printed = line
            self._stop.wait(POLL_SECONDS)

    def fallback_to_terminal(self, message):
        try:
            append_log(message.replace("\n", " "))
        except Exception:
            pass
        self.headless = True
        self.run_headless()

    def run_gui(self):
        try:
            import tkinter as tk
            from tkinter import ttk
        except ImportError as exc:
            self.fallback_to_terminal("Tk is not available: %s" % exc)
            return

        reason = unusable_tk_reason(sys.platform, getattr(tk, "TkVersion", None))
        if reason:
            self.fallback_to_terminal(reason)
            return

        root = None
        try:
            root = tk.Tk()
            self._run_gui_window(root, tk, ttk)
        except Exception:
            try:
                append_log(traceback.format_exc().replace("\n", " "))
            except Exception:
                pass
            if root is not None:
                try:
                    root.destroy()
                except Exception:
                    pass
            self.fallback_to_terminal("The estimate window could not be drawn.")

    def _run_gui_window(self, root, tk, ttk):
        root.title("LOADING STATUS")
        root.attributes("-topmost", True)
        window_w, window_h = 720, 80
        root.geometry("%dx%d+80+80" % (window_w, window_h))
        root.minsize(360, 56)

        bg = "#f4f4f4"
        fg = "#1a1a1a"
        root.configure(bg=bg)

        line_var = tk.StringVar(value=format_line(self.result))
        self._gui_vars = (line_var,)

        frame = tk.Frame(root, bg=bg)
        frame.pack(fill="both", expand=True)
        tk.Label(
            frame,
            textvariable=line_var,
            font=("TkDefaultFont", 16, "bold"),
            bg=bg,
            fg=fg,
            anchor="w",
            justify="left",
        ).pack(fill="both", expand=True, padx=12, pady=12)

        def apply_result(result):
            line_var.set(format_line(result))

        def redraw_macos():
            # Tk Aqua can map a blank window until the geometry changes.
            if sys.platform != "darwin":
                return
            root.update_idletasks()
            width = max(root.winfo_width(), window_w)
            height = max(root.winfo_height(), window_h)
            root.geometry("%dx%d+80+80" % (width + 1, height))
            root.geometry("%dx%d+80+80" % (width, height))
            root.lift()
            root.update()

        def fail_gui(exc):
            try:
                append_log("window error: %s" % exc)
            except Exception:
                pass
            self._gui_error = True
            try:
                root.destroy()
            except Exception:
                pass

        def refresh():
            if self._stop.is_set():
                root.destroy()
                return
            try:
                result = self.step()
                apply_result(result)
                root.after(int(POLL_SECONDS * 1000), refresh)
            except Exception as exc:
                fail_gui(exc)

        def start_refresh():
            # Paint the waiting state first. Polling Live can block the UI thread.
            try:
                apply_result(self.result)
                root.update_idletasks()
                root.update()
                redraw_macos()
                root.after(int(POLL_SECONDS * 1000), refresh)
            except Exception as exc:
                fail_gui(exc)

        def on_close():
            self.stop()
            root.destroy()

        apply_result(self.result)
        root.protocol("WM_DELETE_WINDOW", on_close)
        append_log("companion started", mode="window")
        root.update_idletasks()
        root.update()
        width = root.winfo_width()
        height = root.winfo_height()
        if content_is_too_small(width, height):
            raise RuntimeError(
                "estimate window content size collapsed to %sx%s" % (width, height)
            )
        if window_is_off_screen(
            root.winfo_rootx(),
            root.winfo_rooty(),
            width,
            height,
            root.winfo_screenwidth(),
            root.winfo_screenheight(),
        ):
            root.geometry("%dx%d+80+80" % (window_w, window_h))
            root.update_idletasks()
        visible = [
            child
            for child in frame.winfo_children()
            if child.winfo_ismapped()
            and child.winfo_width() > 1
            and child.winfo_height() > 1
        ]
        if len(visible) < 1:
            raise RuntimeError("estimate window opened with no visible content")
        if sys.platform == "darwin":
            root.lift()
            root.after(10, lambda: root.geometry("%dx%d+80+80" % (window_w + 1, window_h)))
            root.after(20, lambda: root.geometry("%dx%d+80+80" % (window_w, window_h)))
        self._gui_error = False
        root.after(50, start_refresh)
        root.mainloop()
        if self._gui_error and not self._stop.is_set():
            self.fallback_to_terminal("The estimate window stopped; continuing in the terminal.")


def write_pid():
    ensure_data_dir()
    with open(pid_path(), "w") as handle:
        handle.write(str(os.getpid()))
    with open(stamp_path(), "w") as handle:
        handle.write(companion_code_stamp(HERE))
        handle.write("\n")


def clear_pid():
    try:
        os.remove(pid_path())
    except Exception:
        pass
    try:
        os.remove(stamp_path())
    except Exception:
        pass


def daemonize():
    """Detach on macOS and other Unix systems. Windows uses pythonw instead."""
    if os.name == "nt":
        return
    if os.fork() > 0:
        os._exit(0)
    os.setsid()
    if os.fork() > 0:
        os._exit(0)
    sys.stdout.flush()
    sys.stderr.flush()
    devnull = os.open(os.devnull, os.O_RDWR)
    os.dup2(devnull, 0)
    os.dup2(devnull, 1)
    os.dup2(devnull, 2)


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Watch Ableton Live and show an estimated set/sample load percentage."
    )
    parser.add_argument(
        "mode",
        nargs="?",
        choices=("window",),
        help="Use window mode. The default is the terminal service.",
    )
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Print updates in the terminal instead of opening a window.",
    )
    parser.add_argument(
        "--background",
        action="store_true",
        help="Detach and keep running. Status is written to the status file.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Take one reading, print it, and exit.",
    )
    return parser.parse_args(argv)


def main(argv=None):
    raw = list(argv if argv is not None else sys.argv[1:])
    want_window = bool(raw and raw[0] == "window")
    if want_window:
        raw = raw[1:]
    if want_window:
        raw = force_terminal_if_tk_too_old(raw)
    args = parse_args((["window"] if want_window else []) + raw)
    if args.background and not args.once:
        daemonize()
        args.headless = True
    if not want_window:
        args.headless = True
    if "--headless" in raw:
        args.headless = True
        want_window = False
    write_pid()
    app = WatcherApp(args.host, args.port, headless=args.headless or args.background)
    try:
        if not args.once:
            try:
                app.start_control()
            except Exception as exc:
                append_log("control listen failed: %s" % exc)
                print("A watcher is already running. Stop it, then run ./start again.")
                return 1
        if args.once:
            # Give the script a moment to accept and send the first snapshot.
            deadline = time.time() + 2.0
            result = app.step()
            while time.time() < deadline and not app.client.last_snapshot:
                time.sleep(POLL_SECONDS)
                result = app.step()
            print(format_line(result))
            return 0
        if app.headless or not want_window:
            app.run_headless()
        else:
            app.run_gui()
    except KeyboardInterrupt:
        app.stop()
    finally:
        clear_pid()
    return 0


if __name__ == "__main__":
    sys.exit(main())
