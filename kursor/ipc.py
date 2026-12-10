"""Control channel: a unix socket so `kursor toggle` (bound to a
Hyprland key) can talk to the running daemon. Wayland apps cannot grab global
hotkeys, so the compositor runs the command instead."""

from __future__ import annotations

import json
import os
import secrets
import socket
import sys
import tempfile
import threading
from concurrent.futures import Future
from pathlib import Path
from typing import Callable

IS_WINDOWS = sys.platform == "win32"


def socket_path() -> str:
    """Unix socket path (POSIX). On Windows a loopback TCP port is used instead."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and os.path.isdir(runtime):
        return os.path.join(runtime, "kursor.sock")
    if hasattr(os, "getuid"):
        return os.path.join(tempfile.gettempdir(), f"kursor-{os.getuid()}.sock")
    return os.path.join(tempfile.gettempdir(), "kursor.sock")


def tcp_info_path() -> Path:
    from .config import config_dir
    return config_dir() / "ipc.json"


def _read_tcp_info(path: Path | None = None) -> tuple[int, str] | None:
    try:
        data = json.loads((path or tcp_info_path()).read_text())
        return int(data["port"]), str(data["token"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def send(line: str, timeout: float = 2.0, path: str | None = None,
         tcp_info: Path | None = None) -> str | None:
    """Send one command to the daemon. Returns its reply, or None if no
    daemon is listening."""
    payload = line.encode() + b"\n"
    if IS_WINDOWS and path is None or tcp_info is not None:
        info = _read_tcp_info(tcp_info)
        if info is None:
            return None
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        target: object = ("127.0.0.1", info[0])
        payload = info[1].encode() + b" " + payload
    else:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        target = path or socket_path()
    s.settimeout(timeout)
    try:
        s.connect(target)
        s.sendall(payload)
        s.shutdown(socket.SHUT_WR)
        chunks = []
        while True:
            chunk = s.recv(4096)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks).decode(errors="replace").strip()
    except OSError:
        return None
    finally:
        s.close()


class AlreadyRunning(RuntimeError):
    pass


class Server:
    def __init__(self, handler: Callable[[str], str], path: str | None = None):
        self.handler = handler
        self.path = path or socket_path()
        self.sock: socket.socket | None = None
        self._watch = 0

    def start(self) -> None:
        from gi.repository import GLib

        if os.path.exists(self.path):
            if send("ping", path=self.path) is not None:
                raise AlreadyRunning(self.path)
            os.unlink(self.path)  # stale socket from a crashed run
        old_umask = os.umask(0o177)
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.bind(self.path)
        finally:
            os.umask(old_umask)
        sock.listen(8)
        sock.setblocking(False)
        self.sock = sock
        self._watch = GLib.io_add_watch(sock.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN,
                                        self._on_ready)

    def _on_ready(self, _fd, _cond) -> bool:
        if self.sock is None:
            return False
        try:
            conn, _ = self.sock.accept()
        except (BlockingIOError, InterruptedError):
            return True
        except OSError:
            return False
        with conn:
            conn.settimeout(0.5)
            data = b""
            try:
                while len(data) < 4096 and not data.endswith(b"\n"):
                    chunk = conn.recv(1024)
                    if not chunk:
                        break
                    data += chunk
            except OSError:
                return True
            try:
                reply = self.handler(data.decode(errors="replace").strip())
            except Exception as exc:  # keep the daemon alive on handler bugs
                reply = f"error: {exc}"
            try:
                conn.sendall(reply.encode() + b"\n")
            except OSError:
                pass
        return True

    def stop(self) -> None:
        if self._watch:
            from gi.repository import GLib

            GLib.source_remove(self._watch)  # before closing the fd it watches
            self._watch = 0
        if self.sock is not None:
            self.sock.close()
            self.sock = None
        try:
            os.unlink(self.path)
        except OSError:
            pass


class ThreadServer:
    """Toolkit-independent server: a background thread accepts commands and
    runs them on the UI thread through `call_in_ui(fn) -> result`."""

    def __init__(self, handler: Callable[[str], str], call_in_ui: Callable[[Callable], object],
                 path: str | None = None, tcp_info: Path | None = None) -> None:
        self.handler = handler
        self.call_in_ui = call_in_ui
        self.use_tcp = (IS_WINDOWS and path is None) or tcp_info is not None
        self.path = path or socket_path()
        self.tcp_info = tcp_info
        self.token = ""
        self.sock: socket.socket | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self.use_tcp:
            info_path = self.tcp_info or tcp_info_path()
            if _read_tcp_info(info_path) is not None and send("ping", tcp_info=info_path) is not None:
                raise AlreadyRunning(str(info_path))
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(("127.0.0.1", 0))
            self.token = secrets.token_hex(16)
            info_path.parent.mkdir(parents=True, exist_ok=True)
            info_path.write_text(json.dumps({"port": sock.getsockname()[1], "token": self.token}))
            try:
                os.chmod(info_path, 0o600)
            except OSError:
                pass
            self._info_path = info_path
        else:
            if os.path.exists(self.path):
                if send("ping", path=self.path) is not None:
                    raise AlreadyRunning(self.path)
                os.unlink(self.path)  # stale socket from a crashed run
            old_umask = os.umask(0o177)
            try:
                sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                sock.bind(self.path)
            finally:
                os.umask(old_umask)
        sock.listen(8)
        sock.settimeout(0.3)
        self.sock = sock
        self._thread = threading.Thread(target=self._loop, name="kursor-ipc", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()  # type: ignore[union-attr]
            except socket.timeout:
                continue
            except OSError:
                return
            with conn:
                self._serve(conn)

    def _serve(self, conn: socket.socket) -> None:
        conn.settimeout(0.5)
        data = b""
        try:
            while len(data) < 4096 and not data.endswith(b"\n"):
                chunk = conn.recv(1024)
                if not chunk:
                    break
                data += chunk
        except OSError:
            return
        line = data.decode(errors="replace").strip()
        if self.use_tcp:
            token, _, line = line.partition(" ")
            if not secrets.compare_digest(token, self.token):
                return  # wrong or missing token: ignore silently
        try:
            reply = str(self.call_in_ui(lambda: self.handler(line)))
        except Exception as exc:  # keep the daemon alive on handler bugs
            reply = f"error: {exc}"
        try:
            conn.sendall(reply.encode() + b"\n")
        except OSError:
            pass

    def stop(self) -> None:
        self._stop.set()
        if self.sock is not None:
            self.sock.close()
            self.sock = None
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=1)
        for leftover in ((self._info_path,) if self.use_tcp and hasattr(self, "_info_path") else (self.path,)):
            try:
                os.unlink(leftover)
            except OSError:
                pass


def future_runner(post: Callable[[Callable], None], timeout: float = 5.0):
    """Build a `call_in_ui` from a function that schedules a callable on the UI
    thread (`post`). The calling thread blocks until the result is ready."""
    def call_in_ui(fn: Callable) -> object:
        fut: Future = Future()

        def run() -> None:
            try:
                fut.set_result(fn())
            except Exception as exc:
                fut.set_exception(exc)

        post(run)
        return fut.result(timeout)

    return call_in_ui
