"""Tests of hassan_hou/update.py (and what it uses of messages, backpack and
the server), in hython without a UI:

    set HASSAN_NO_AUTOSTART=1
    hython tests/test_update.py

GitHub and Moseng's Backpack are fakes on loopback ports; nothing reaches the
network, the artist's Backpack (port 29711) or a running Houdini (29700).
"""

import http.server
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "python3.11libs"))
os.environ["HASSAN_NO_AUTOSTART"] = "1"
os.environ["HASSAN_NO_UPDATE_CHECK"] = "1"

from hassan_hou import backpack, messages, protocol, server, update  # noqa: E402


class FakeGitHub:
    """GitHub's `/repos/<repo>/releases/latest` on a loopback port."""

    def __init__(self):
        self.release = None     # the JSON served; None: 404
        self.requests = []
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                fake.requests.append(self.path)
                body = json.dumps(fake.release).encode("utf-8") if fake.release else b'{"message": "Not Found"}'
                self.send_response(200 if fake.release else 404)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def publish(self, tag, prerelease=False, draft=False):
        self.release = {"tag_name": tag, "name": tag, "body": "What changed in %s" % tag,
                        "prerelease": prerelease, "draft": draft,
                        "html_url": "https://github.com/%s/releases/tag/%s" % (update.REPO, tag), "assets": []}

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class FakeBackpack:
    """Moseng's Backpack's hand-off port: banner, one JSON body, OK."""

    def __init__(self):
        self.bodies = []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                conn.sendall(b"MOSENG-BACKPACK 1\n")
                data = b""
                while True:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                self.bodies.append(json.loads(data.decode("utf-8")))
                conn.sendall(b"OK\n")

    def close(self):
        self.sock.close()


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (update.STATE, update.installed_version, os.environ.get("HASSAN_UPDATE_API"))
        update.STATE = os.path.join(self.tmp.name, "update.json")
        update.installed_version = lambda root="": "0.1.0"
        self.github = FakeGitHub()
        os.environ["HASSAN_UPDATE_API"] = self.github.url

    def tearDown(self):
        update.STATE, update.installed_version, api = self.saved
        if api is None:
            os.environ.pop("HASSAN_UPDATE_API", None)
        else:
            os.environ["HASSAN_UPDATE_API"] = api
        self.github.close()
        self.tmp.cleanup()

    def test_versions(self):
        order = ["0.1.0", "0.1.1", "0.2.0-alpha", "0.2.0-alpha.1", "0.2.0-alpha.beta", "0.2.0-beta.2",
                 "0.2.0-beta.11", "0.2.0-rc.1", "v0.2.0", "0.10.0", "1.0.0"]
        for a, b in zip(order, order[1:]):
            self.assertTrue(update.newer(b, a), "%s > %s" % (b, a))
            self.assertFalse(update.newer(a, b), "%s < %s" % (a, b))
        self.assertEqual(update.parse_version("v1.4"), update.parse_version("1.4.0"))
        self.assertEqual(update.parse_version("1.2.3+build.5"), update.parse_version("1.2.3"))
        for bad in ["", "beta-1", "v1", "1.2.3.4", "1.x.0", "1.2.3-"]:
            self.assertIsNone(update.parse_version(bad), bad)
        self.assertTrue(update.newer("0.1.0", ""), "an unknown installed version is older")
        self.assertFalse(update.newer("beta-2", "0.1.0"))

    def test_installed_version(self):
        update.installed_version = self.saved[1]
        with open(os.path.join(self.tmp.name, "package.json"), "w") as f:
            json.dump({"label": "Moseng's Hassan", "version": "0.3.1", "path": "$PACKAGE"}, f)
        self.assertEqual(update.installed_version(self.tmp.name), "0.3.1")
        self.assertEqual(update.installed_version(os.path.join(self.tmp.name, "none")), "")
        self.assertTrue(update.parse_version(update.installed_version()), "this repo's package.json")
        self.assertTrue(os.path.isfile(os.path.join(update.package_root(), "package.json")))

    def test_latest_release(self):
        self.assertIsNone(update.latest_release(), "no release yet (404)")
        self.github.publish("v0.2.0")
        r = update.latest_release()
        self.assertEqual((r["tag"], r["version"], r["notes"]), ("v0.2.0", "0.2.0", "What changed in v0.2.0"))
        self.assertEqual(self.github.requests[-1], "/repos/%s/releases/latest" % update.REPO)
        self.github.publish("v0.3.0-beta.1", prerelease=True)
        self.assertIsNone(update.latest_release())
        self.github.publish("beta-2")
        self.assertIsNone(update.latest_release(), "not a version tag")
        dead = socket.socket()
        dead.bind(("127.0.0.1", 0))
        port = dead.getsockname()[1]
        dead.close()
        with self.assertRaises(OSError):
            update.latest_release(api="http://127.0.0.1:%d" % port, timeout=2)

    def test_check_asks_rarely_and_skips(self):
        self.github.publish("v0.2.0")
        now = time.time()
        self.assertEqual(update.check(now=now)["version"], "0.2.0")
        asked = len(self.github.requests)
        self.assertEqual(update.check(now=now + 60)["version"], "0.2.0", "the kept answer")
        self.assertEqual(len(self.github.requests), asked, "GitHub isn't asked again within six hours")
        self.github.publish("v0.2.1")
        self.assertEqual(update.check(now=now + update.EVERY + 1)["version"], "0.2.1")
        update.skip("0.2.1")
        self.assertIsNone(update.check(now=now + update.EVERY + 2))
        self.github.publish("v0.2.2")
        self.assertEqual(update.check(force=True)["version"], "0.2.2", "a later one is offered again")
        update.installed_version = lambda root="": "0.2.2"
        self.assertIsNone(update.check(force=True), "up to date")

    def test_background_check_needs_a_ui(self):
        update._started = False
        os.environ.pop("HASSAN_NO_UPDATE_CHECK", None)
        try:
            self.github.publish("v9.0.0")
            update.check_in_background()
            self.assertFalse(update._started, "no check in hython / batch")
            self.assertEqual(self.github.requests, [])
        finally:
            os.environ["HASSAN_NO_UPDATE_CHECK"] = "1"

    def test_offer(self):
        release = {"version": "0.2.0", "notes": "notes", "page": "https://github.com/x"}
        self.assertEqual(update.offer(release), update.LATER, "without a UI: Later")
        choose, show, root = messages.choose, backpack.show_updates, update.package_root
        asked = []
        shown = []
        try:
            # A git checkout (this repo): told to pull, no Backpack button.
            messages.choose = lambda text, buttons, **kw: asked.append((text, buttons)) or 0
            self.assertTrue(os.path.exists(os.path.join(root(), ".git")))
            self.assertEqual(update.offer(release), update.LATER)
            self.assertIn("git checkout", asked[-1][0])
            self.assertNotIn(update.UPDATE, asked[-1][1])
            # An installed Hassan.
            update.package_root = lambda: self.tmp.name
            messages.choose = lambda text, buttons, **kw: list(buttons).index(update.SKIP)
            self.assertEqual(update.offer(release), update.SKIP)
            self.github.publish("v0.2.0")
            self.assertIsNone(update.check(force=True), "skipped")
            messages.choose = lambda text, buttons, **kw: list(buttons).index(update.UPDATE)
            backpack.show_updates = lambda: shown.append(1) or True
            self.assertEqual(update.offer(release), update.UPDATE)
            self.assertEqual(shown, [1], "Backpack's Updates dialog was asked for")
        finally:
            messages.choose, backpack.show_updates, update.package_root = choose, show, root

    def test_backpack_opens_its_updates_dialog(self):
        fake = FakeBackpack()
        old = os.environ.get("HASSAN_BACKPACK_PORT")
        os.environ["HASSAN_BACKPACK_PORT"] = str(fake.port)
        try:
            self.assertTrue(backpack.show_updates())
            self.assertTrue(backpack.notify("cooked"))
            self.assertEqual(fake.bodies, [{"updates": "hassan"}, {"notice": "cooked"}])
        finally:
            fake.close()
            if old is None:
                os.environ.pop("HASSAN_BACKPACK_PORT", None)
            else:
                os.environ["HASSAN_BACKPACK_PORT"] = old
        self.assertFalse(backpack.show_updates(), "Backpack not running")

    def test_backpack_says_it_updated_hassan(self):
        reply = update.on_updated({"hassan_version": "0.2.0", "path": update.package_root().replace("\\", "/")})
        self.assertEqual((reply["status"], reply["ours"]), ("ok", True))
        reply = update.on_updated({"hassan_version": "0.2.0", "path": "J:/elsewhere/Moseng_Hassan"})
        self.assertEqual((reply["status"], reply["ours"]), ("ok", False))

        # Through the server, as Moseng's Backpack sends it.
        srv = server.HassanServer(port=29799)
        srv.start()
        try:
            with socket.create_connection(("127.0.0.1", 29799), timeout=5) as sock:
                sock.sendall(protocol.encode_message({"version": 1, "action": "hassan_updated",
                                                      "hassan_version": "0.2.0", "path": update.package_root()}))
                answer = protocol.recv_message(sock)
        finally:
            srv.stop()
        self.assertEqual(answer["status"], "ok")
        self.assertTrue(answer["ours"])


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
