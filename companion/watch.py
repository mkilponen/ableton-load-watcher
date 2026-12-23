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
import traceback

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
MIN_TK_VERSION = 8.6
MIN_CONTENT_SIZE = 50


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
    print(reason)
    print(gui_environment_text(tk_version))
    print("Not opening a window. Showing the estimate in this terminal.")
    sys.stdout.flush()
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

    def fallback_to_terminal(self, message):
        print(message)
        print(gui_environment_text())
        print("Falling back to the terminal display.")
        sys.stdout.flush()
        try:
            append_log(message.replace("\n", " "))
        except Exception as exc:
            print("Could not write the companion log: %s" % exc)
        self.headless = True
        self.run_headless()

    def run_gui(self):
        try:
            import tkinter as tk
            from tkinter import ttk
        except ImportError as exc:
            self.fallback_to_terminal("Tk is not available: %s" % exc)
            return

        print(gui_environment_text(getattr(tk, "TkVersion", None)))
        sys.stdout.flush()
        reason = unusable_tk_reason(sys.platform, getattr(tk, "TkVersion", None))
        if reason:
            self.fallback_to_terminal(reason)
            return

        root = None
        try:
            root = tk.Tk()
            self._run_gui_window(root, tk, ttk)
        except Exception:
            traceback.print_exc()
            if root is not None:
                try:
                    root.destroy()
                except Exception:
                    pass
            self.fallback_to_terminal("The estimate window could not be drawn.")

    def _run_gui_window(self, root, tk, ttk):
        root.title("Ableton load estimate")
        root.attributes("-topmost", True)
        window_w, window_h = 420, 280
        root.geometry("%dx%d+80+80" % (window_w, window_h))
        root.minsize(360, 240)

        # Explicit colours so labels stay readable if macOS is in dark mode
        # and the Tk theme would otherwise paint text the same as the window.
        bg = "#f4f4f4"
        fg = "#1a1a1a"
        muted = "#555555"
        root.configure(bg=bg)

        percent_var = tk.StringVar(value="--")
        status_var = tk.StringVar(value="Waiting for Live")
        detail_var = tk.StringVar(
            value="Waiting for Ableton Live and the LoadWatcher control surface."
        )
        meta_var = tk.StringVar(value="No set  ·  Live ?")
        samples_var = tk.StringVar(
            value="Tracks 0  ·  clips 0  ·  samples 0 ready / 0 pending / 0 missing"
        )
        # Keep the variables alive for the life of the window.
        self._gui_vars = (percent_var, status_var, detail_var, meta_var, samples_var)

        frame = tk.Frame(root, bg=bg)
        frame.pack(fill="both", expand=True)

        pad = {"padx": 12, "pady": 4}
        tk.Label(frame, text="Load estimate", font=("TkDefaultFont", 11), bg=bg, fg=fg).pack(
            **pad
        )
        tk.Label(
            frame,
            textvariable=percent_var,
            font=("TkDefaultFont", 36, "bold"),
            bg=bg,
            fg=fg,
        ).pack()
        tk.Label(
            frame,
            text="Estimate, not a value Live reports",
            bg=bg,
            fg=muted,
        ).pack()
        bar = ttk.Progressbar(frame, maximum=100, mode="determinate")
        bar.pack(fill="x", padx=16, pady=8)
        tk.Label(
            frame,
            textvariable=status_var,
            font=("TkDefaultFont", 12, "bold"),
            bg=bg,
            fg=fg,
        ).pack(**pad)
        tk.Label(
            frame,
            textvariable=detail_var,
            wraplength=380,
            justify="center",
            bg=bg,
            fg=fg,
        ).pack(**pad)
        tk.Label(
            frame,
            textvariable=samples_var,
            wraplength=380,
            justify="center",
            bg=bg,
            fg=fg,
        ).pack(**pad)
        tk.Label(frame, textvariable=meta_var, bg=bg, fg=muted).pack(**pad)

        def apply_result(result):
            if result.get("percent") is None:
                percent_var.set("--")
                bar["value"] = 0
            else:
                percent_var.set("%s%%" % result["percent"])
                bar["value"] = result["percent"]
            status_var.set(result.get("status") or "Waiting for Live")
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
            traceback.print_exc()
            print("The estimate window hit an error: %s" % exc)
            sys.stdout.flush()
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
        append_log("companion started with window")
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
        if len(visible) < 3:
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
    raw = list(argv if argv is not None else sys.argv[1:])
    raw = force_terminal_if_tk_too_old(raw)
    args = parse_args(raw)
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
