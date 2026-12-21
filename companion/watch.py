#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Leave this running beside Ableton Live. It shows an estimated load percentage."""

from __future__ import absolute_import, print_function, unicode_literals

import argparse
import json
import os
import socket
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from estimate import LoadEstimator  # noqa: E402
from paths import companion_data_dir, log_path, pid_path, status_path  # noqa: E402
from protocol import DEFAULT_HOST, DEFAULT_PORT, LineBuffer, encode_message  # noqa: E402

POLL_SECONDS = 0.25
CONNECT_TIMEOUT = 0.6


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
    os.replace(tmp, path)


def append_log(message):
    ensure_data_dir()
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(log_path(), "a") as handle:
        handle.write("%s %s\n" % (stamp, message))


class WatchClient(object):
    def __init__(self, host, port):
        self.host = host
        self.port = port
        self.sock = None
        self.buffer = LineBuffer()
        self.last_snapshot = None
        self.last_snapshot_at = None
        self.connected = False

    def close(self):
        self.connected = False
        if self.sock is not None:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None
        self.buffer = LineBuffer()

    def connect(self):
        self.close()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(CONNECT_TIMEOUT)
        try:
            sock.connect((self.host, self.port))
            sock.sendall(encode_message({"cmd": "hello", "v": 1}))
            sock.settimeout(0.05)
        except Exception:
            try:
                sock.close()
            except Exception:
                pass
            return False
        self.sock = sock
        self.connected = True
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
            self.close()
            return None
        snapshot = None
        for message in messages:
            if message.get("type") == "snapshot":
                snapshot = message
        if snapshot is not None:
            self.last_snapshot = snapshot
            self.last_snapshot_at = time.time()
        return snapshot


def format_line(result):
    if result.get("percent") is None:
        percent = "--"
    else:
        percent = "%s%%" % result["percent"]
    counts = result.get("counts") or {}
    return (
        "Load estimate %s | %s | %s | samples %s ready, %s pending, %s missing | %s"
        % (
            percent,
            result.get("status") or "",
            result.get("song_name") or "no set",
            counts.get("ready", 0),
            counts.get("pending", 0),
            counts.get("missing", 0),
            result.get("detail") or "",
        )
    )


class WatcherApp(object):
    def __init__(self, host, port, headless=False):
        self.client = WatchClient(host, port)
        self.estimator = LoadEstimator()
        self.headless = headless
        self.result = self.estimator.update(connected=False)
        self._stop = threading.Event()
        self._last_printed = None

    def stop(self):
        self._stop.set()
        self.client.close()

    def step(self):
        if not self.client.connected:
            self.client.connect()
        if self.client.connected:
            self.client.poll()
        seconds = None
        if self.client.last_snapshot_at is not None:
            seconds = time.time() - self.client.last_snapshot_at
        connected = bool(self.client.connected and self.client.last_snapshot is not None)
        if connected and seconds is not None and seconds > 8.0:
            connected = False
        self.result = self.estimator.update(
            snapshot=self.client.last_snapshot,
            connected=connected,
            seconds_since_snapshot=seconds,
        )
        payload = dict(self.result)
        payload["updated_at"] = time.time()
        payload["host"] = self.client.host
        payload["port"] = self.client.port
        try:
            ensure_data_dir()
            write_json(status_path(), payload)
        except Exception as exc:
            append_log("status write failed: %s" % exc)
        return self.result

    def run_headless(self):
        append_log("companion started headless")
        while not self._stop.is_set():
            result = self.step()
            line = format_line(result)
            if line != self._last_printed:
                print(line)
                sys.stdout.flush()
                self._last_printed = line
            self._stop.wait(POLL_SECONDS)

    def run_gui(self):
        try:
            import tkinter as tk
            from tkinter import ttk
        except ImportError:
            print("Tk is not available; falling back to the terminal display.")
            self.headless = True
            self.run_headless()
            return

        root = tk.Tk()
        root.title("Ableton load estimate")
        root.attributes("-topmost", True)
        root.geometry("420x280")
        root.minsize(360, 240)

        percent_var = tk.StringVar(value="--")
        status_var = tk.StringVar(value="Waiting for Live")
        detail_var = tk.StringVar(value="The number is an estimate, not a Live API value.")
        meta_var = tk.StringVar(value="")
        samples_var = tk.StringVar(value="")

        pad = {"padx": 12, "pady": 4}
        ttk.Label(root, text="Load estimate", font=("TkDefaultFont", 11)).pack(**pad)
        ttk.Label(root, textvariable=percent_var, font=("TkDefaultFont", 36, "bold")).pack()
        ttk.Label(root, text="Estimate, not a value Live reports", foreground="#666").pack()
        bar = ttk.Progressbar(root, maximum=100, mode="determinate")
        bar.pack(fill="x", padx=16, pady=8)
        ttk.Label(root, textvariable=status_var, font=("TkDefaultFont", 12, "bold")).pack(**pad)
        ttk.Label(root, textvariable=detail_var, wraplength=380, justify="center").pack(**pad)
        ttk.Label(root, textvariable=samples_var, wraplength=380, justify="center").pack(**pad)
        ttk.Label(root, textvariable=meta_var, foreground="#666").pack(**pad)

        def refresh():
            if self._stop.is_set():
                root.destroy()
                return
            result = self.step()
            if result.get("percent") is None:
                percent_var.set("--")
                bar["value"] = 0
            else:
                percent_var.set("%s%%" % result["percent"])
                bar["value"] = result["percent"]
            status_var.set(result.get("status") or "")
            detail_var.set(result.get("detail") or "")
            counts = result.get("counts") or {}
            samples_var.set(
                "Tracks %s  ·  clips %s  ·  samples %s ready / %s pending / %s missing"
                % (
                    counts.get("tracks", 0),
                    counts.get("clips", 0),
                    counts.get("ready", 0),
                    counts.get("pending", 0),
                    counts.get("missing", 0),
                )
            )
            song = result.get("song_name") or "No set"
            version = result.get("live_version") or "?"
            meta_var.set("%s  ·  Live %s" % (song, version))
            root.after(int(POLL_SECONDS * 1000), refresh)

        def on_close():
            self.stop()
            root.destroy()

        root.protocol("WM_DELETE_WINDOW", on_close)
        append_log("companion started with window")
        root.after(50, refresh)
        root.mainloop()


def write_pid():
    ensure_data_dir()
    with open(pid_path(), "w") as handle:
        handle.write(str(os.getpid()))


def clear_pid():
    try:
        os.remove(pid_path())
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
    args = parse_args(argv if argv is not None else sys.argv[1:])
    if args.background and not args.once:
        daemonize()
        args.headless = True
    write_pid()
    app = WatcherApp(args.host, args.port, headless=args.headless or args.background)
    try:
        if args.once:
            # Give the script a moment to accept and send the first snapshot.
            deadline = time.time() + 2.0
            result = app.step()
            while time.time() < deadline and not app.client.last_snapshot:
                time.sleep(POLL_SECONDS)
                result = app.step()
            print(format_line(result))
            print(json.dumps(result, indent=2, sort_keys=True))
            return 0
        if app.headless:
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
