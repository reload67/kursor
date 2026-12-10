import os
import stat
import tempfile
from pathlib import Path
import threading
import unittest
from unittest import mock

from kursor import hypr, ipc

FAKE_JSON = ('[{"name":"DP-1","x":0,"y":0,"width":2560,"height":1440,"scale":1.0,'
             '"focused":true},{"name":"HDMI-A-1","x":2560,"y":0,"width":1920,'
             '"height":1080,"scale":1.25,"focused":false},{"broken":true}]')


class HyprTests(unittest.TestCase):
    def _with_fake_hyprctl(self, script):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path = os.path.join(d.name, "hyprctl")
        with open(path, "w") as fh:
            fh.write("#!/bin/sh\n" + script)
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        return mock.patch.dict(os.environ, {"PATH": d.name + ":/usr/bin:/bin"})

    def test_parses_monitors_and_skips_malformed(self):
        with self._with_fake_hyprctl(f"cat <<'EOF'\n{FAKE_JSON}\nEOF\n"):
            mons = hypr.monitors()
        self.assertEqual([m["name"] for m in mons], ["DP-1", "HDMI-A-1"])
        self.assertEqual(mons[1]["x"], 2560)
        self.assertTrue(mons[0]["focused"])

    def test_missing_binary_or_failure_gives_empty_list(self):
        with mock.patch.dict(os.environ, {"PATH": "/nonexistent"}):
            self.assertEqual(hypr.monitors(), [])
        with self._with_fake_hyprctl("exit 1\n"):
            self.assertEqual(hypr.monitors(), [])
        with self._with_fake_hyprctl("echo 'not json'\n"):
            self.assertEqual(hypr.monitors(), [])


class IpcTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "s.sock")

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_daemon_returns_none(self):
        self.assertIsNone(ipc.send("toggle", path=self.path))

    def test_roundtrip_with_main_loop(self):
        from gi.repository import GLib

        server = ipc.Server(lambda line: "echo:" + line, path=self.path)
        server.start()
        loop = GLib.MainLoop()
        out = {}

        def client():
            out["a"] = ipc.send("hello world", path=self.path)
            out["b"] = ipc.send("x", path=self.path)
            loop.quit()

        threading.Thread(target=client).start()
        GLib.timeout_add_seconds(5, loop.quit)
        loop.run()
        server.stop()
        self.assertEqual(out, {"a": "echo:hello world", "b": "echo:x"})
        self.assertFalse(os.path.exists(self.path))  # stop() cleans up

    def test_socket_is_private_and_second_server_refused(self):
        from gi.repository import GLib

        server = ipc.Server(lambda line: "pong", path=self.path)
        server.start()
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        res = {}

        def second():
            try:
                ipc.Server(lambda line: "x", path=self.path).start()
                res["r"] = "started"
            except ipc.AlreadyRunning:
                res["r"] = "refused"

        loop = GLib.MainLoop()
        # start() probes the live daemon, so it runs in a thread while the loop serves it
        t = threading.Thread(target=lambda: (second(), loop.quit()))
        t.start()
        GLib.timeout_add_seconds(5, loop.quit)
        loop.run()
        t.join()
        server.stop()
        self.assertEqual(res.get("r"), "refused")

    def test_stale_socket_is_replaced(self):
        import socket
        stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        stale.bind(self.path)
        stale.close()  # leaves the file, nobody listening
        server = ipc.Server(lambda line: "pong", path=self.path)
        server.start()  # must not raise
        server.stop()


if __name__ == "__main__":
    unittest.main()


class ThreadServerTests(unittest.TestCase):
    """The server used by the Qt app (and by Windows). The 'UI thread' here is
    just the thread that drains a queue."""

    def _run(self, **server_kwargs):
        import queue

        jobs: "queue.Queue" = queue.Queue()
        server = ipc.ThreadServer(lambda line: "echo:" + line,
                                  ipc.future_runner(jobs.put), **server_kwargs)
        server.start()
        stop = threading.Event()

        def ui():
            while not stop.is_set():
                try:
                    jobs.get(timeout=0.05)()
                except queue.Empty:
                    pass

        t = threading.Thread(target=ui)
        t.start()
        self.addCleanup(lambda: (stop.set(), t.join(), server.stop()))
        return server

    def test_unix_roundtrip_and_private_socket(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "k.sock")
        self._run(path=path)
        self.assertEqual(ipc.send("hello", path=path), "echo:hello")
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_second_instance_refused(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "k.sock")
        self._run(path=path)
        with self.assertRaises(ipc.AlreadyRunning):
            ipc.ThreadServer(lambda l: "x", lambda f: f(), path=path).start()

    def test_tcp_mode_needs_the_token(self):
        info = Path(tempfile.mkdtemp()) / "ipc.json"
        self._run(tcp_info=info)
        self.assertEqual(ipc.send("ping", tcp_info=info), "echo:ping")
        import json
        import socket
        port = json.loads(info.read_text())["port"]
        for payload in (b"ping\n", b"wrongtoken ping\n"):
            s = socket.create_connection(("127.0.0.1", port), timeout=1)
            s.sendall(payload)
            s.shutdown(socket.SHUT_WR)
            self.assertEqual(s.recv(100), b"")  # no answer without the token
            s.close()

    def test_no_daemon_tcp_returns_none(self):
        self.assertIsNone(ipc.send("ping", tcp_info=Path(tempfile.mkdtemp()) / "none.json"))

    def test_handler_exception_does_not_kill_server(self):
        import queue
        jobs: "queue.Queue" = queue.Queue()
        d = tempfile.mkdtemp()
        path = os.path.join(d, "k.sock")

        def handler(line):
            if line == "boom":
                raise RuntimeError("bad")
            return "ok"

        server = ipc.ThreadServer(handler, ipc.future_runner(jobs.put), path=path)
        server.start()
        stop = threading.Event()
        t = threading.Thread(target=lambda: [jobs.get(timeout=0.05)() if not jobs.empty() else stop.wait(0.02)
                                             for _ in iter(stop.is_set, True)])
        t.start()
        self.addCleanup(lambda: (stop.set(), t.join(), server.stop()))
        self.assertTrue(ipc.send("boom", path=path).startswith("error:"))
        self.assertEqual(ipc.send("fine", path=path), "ok")
