import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

import deploy
import factory as f
import news_server


class Releases(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        self.enterContext(patch.object(f, "RUNS", home / "runs"))
        self.repo = home / "project"
        f.init(self.repo)
        self.d = f.RUNS / "ticket"
        self.d.mkdir(parents=True)
        f.save(self.d / "project.json", dict(repo=str(self.repo)))
        self.root = deploy.folder(str(self.repo))
        srv = news_server.ThreadingHTTPServer(("127.0.0.1", 0), news_server.Handler)
        srv.release = self.root
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.enterContext(
            patch.object(deploy, "port_for", return_value=srv.server_port)
        )
        self.enterContext(patch.object(deploy, "start"))

    def test_versions(self):
        def build(d, run, root, version, progress):
            site = root / version
            site.mkdir()
            (site / "index.html").write_text(run)
            return dict(
                version=version,
                sha=deploy.digest(site),
                job=d.name,
                base="test",
                run="test",
                evidence="bound",
            )

        self.enterContext(patch.object(deploy, "build", side_effect=build))
        self.enterContext(patch.object(f.assurance, "identity", return_value="bound"))
        self.enterContext(patch.object(f.assurance, "require"))

        def release(text, rollback=""):
            deploy.request(self.d, text, rollback).result(timeout=5)
            state = deploy.info(str(self.repo))
            with urlopen(state["url"], timeout=2) as response:
                return state, response.read()

        state, body = release("one")
        first = state["current"]["version"]
        self.assertEqual(body, b"one")
        state, body = release("two")
        second = state["current"]["version"]
        self.assertEqual(body, b"two")
        with self.assertRaises(ValueError):
            deploy.request(self.d, None, expected=first)
        with patch.object(deploy, "probe", side_effect=ValueError("probe failed")):
            state, body = release("three")
        self.assertEqual(state["error"], "probe failed")
        self.assertEqual(body, b"two")
        state, body = release(None, first)
        self.assertEqual(body, b"one")
        (self.root / second / "index.html").write_text("tampered")
        state, body = release(None, second)
        self.assertIn("已改变", state["error"])
        self.assertEqual(body, b"one")
        self.assertEqual(
            [h["action"] for h in state["history"]], ["回滚", "重新部署", "部署"]
        )

    def test_export(self):
        (self.repo / ".env.json").write_text("private")
        deploy.export(self.repo, f.RUNS / "public")
        site = f.RUNS / "public"
        self.assertTrue((site / "index.html").is_file())
        self.assertFalse((site / ".env.json").exists())
        self.assertFalse((site / ".git").exists())
