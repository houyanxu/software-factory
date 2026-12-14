import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

import dashboard as web
import delivery
import engine as e
import factory as f
import metering


class WebTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.enterContext(patch.object(f, "RUNS", self.root / "runs"))
        self.enterContext(patch.object(e, "states", {}))
        self.enterContext(
            patch.object(e, "prefs", dict(default="", rules=[], active="", rates={}))
        )
        self.enterContext(patch.object(e, "settings_path", self.root / "settings.json"))
        self.repo = self.root / "repo"
        f.init(self.repo)
        self.plan = {
            "spec": "显示列表",
            "cases": [
                {"name": "标题", "steps": [["goto", "/"], ["visible", "我的工单"]]},
                {
                    "name": "刷新",
                    "steps": [["goto", "/"], ["reload"], ["visible", "共 2 项"]],
                },
            ],
        }
        self.enterContext(patch.object(f.ai, "design", return_value=self.plan))
        self.enterContext(
            patch.object(
                f.ai,
                "inspect_change",
                return_value={"verdict": "pass", "summary": "覆盖需求"},
            )
        )
        self.enterContext(
            patch.object(
                f.ai,
                "triage",
                return_value=dict(route="change", summary="增加列表", questions=[]),
            )
        )
        self.enterContext(
            patch.object(
                f.ai,
                "audit",
                return_value=dict(
                    verdict="pass",
                    summary="覆盖原始目标",
                    questions=[],
                    cases=[
                        dict(
                            name="刷新保留标题",
                            steps=[["goto", "/"], ["reload"], ["visible", "我的工单"]],
                        )
                    ],
                ),
            )
        )
        self.enterContext(
            patch.object(f.ai, "ask", side_effect=AssertionError("测试不得调用模型"))
        )

    def wait(self, ids):
        for _ in range(200):
            if all(e.states[i]["status"] not in ["queued", "running"] for i in ids):
                return
            time.sleep(0.1)
        self.fail("queue timeout")

    def test_concurrency(self):
        barrier = threading.Barrier(2, timeout=6)

        def plan(*args):
            barrier.wait()
            return self.plan

        f.ai.design.side_effect = plan
        ids = [
            e.action(dict(op="create", repo=str(self.repo), task=t, type="static"))
            for t in ["a", "b"]
        ]
        self.wait(ids)
        self.assertEqual([e.states[j]["status"] for j in ids], ["review", "review"])

    def test_automatic_release(self):
        job = e.action(
            dict(op="create", repo=str(self.repo), task="发布测试", type="static")
        )
        self.wait([job])
        d = f.job(job)
        with patch.object(f, "build"), patch.object(e.deploy, "request") as request:
            e.action(dict(op="approve", id=job, token=f.load(d)[3], autoDeploy=True))
            self.wait([job])
            request.assert_called_once_with(d, e.latest(d), auto=True)
        e.change(d, "failed")
        with self.assertRaises(ValueError):
            e.action(dict(op="deploy", id=job, expected=""))

    def test_meter(self):
        self.assertAlmostEqual(
            metering.cost(
                dict(
                    model="test",
                    input_tokens=100,
                    cached_input_tokens=80,
                    output_tokens=20,
                ),
                {"test": [2, 1, 3]},
            ),
            0.00018,
        )

    def test_restart_and_applied_delivery(self):
        import hashlib
        import subprocess

        d = f.plan_job(
            self.repo, f.read(f.HOME / "factory.json"), "首张", self.plan, False
        )
        run = d / "run1"
        run.mkdir()
        (self.repo / "index.html").write_text("已交付")
        diff = subprocess.check_output(
            ["git", "-C", str(self.repo), "diff", "--binary", "HEAD"]
        )
        (run / "change.patch").write_bytes(diff)
        f.save(
            run / "passed.json",
            dict(
                sha256=hashlib.sha256(diff).hexdigest(),
                approval=f.load(d)[3],
                seconds=1,
            ),
        )
        e.register(d)
        e.change(d, "applied")
        base = f.git(self.repo, "rev-parse", "HEAD")
        (self.repo / "notes.txt").write_text("其他更改")
        with self.assertRaises(ValueError):
            e.prepare_repo(self.repo, d.name)
        (self.repo / "notes.txt").unlink()
        server = web.ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with patch("sys.argv", ["dashboard.py"]), sync_playwright() as pw:
            b = pw.chromium.launch(channel="chrome")
            page = b.new_page()
            page.set_default_timeout(8000)
            page.goto("http://127.0.0.1:" + str(server.server_port))
            page.get_by_role("button", name="新建工单").click()
            page.locator("#type").select_option("static")
            page.locator("#repo").fill(str(self.repo))
            page.get_by_label("需求描述").fill("测试第二张工单")
            with patch.object(web, "secret", "rotated"):
                page.get_by_role("button", name="生成规格").click()
                btn = page.get_by_role("button", name="仅提交上次交付到本地并生成规格")
                expect(btn).to_be_visible()
                self.assertEqual(f.git(self.repo, "rev-parse", "HEAD"), base)
                f.ai.design.assert_not_called()
                btn.click()
                expect(page.get_by_role("button", name="确认规格并开发")).to_be_visible(
                    timeout=10000
                )
                f.ai.design.assert_called_once()
                self.assertEqual(f.ai.design.call_args.args[0], "测试第二张工单")
                self.assertEqual(f.git(self.repo, "status", "--porcelain"), "")
            b.close()

    def test_ui(self):
        def edit(task, plan, work, *args):
            (args[0] / "summary.md").write_text("已交付列表")
            (work / "index.html").write_text(
                '<meta charset="utf-8"><h1>我的工单</h1><p>共 2 项</p>'
            )

        self.enterContext(patch.object(f.ai, "develop", side_effect=edit))
        server = web.ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with patch("sys.argv", ["dashboard.py"]), sync_playwright() as pw:
            b = pw.chromium.launch(channel="chrome")
            page = b.new_page()
            page.set_default_timeout(12000)
            page.on("pageerror", lambda err: print("page error", err))
            url = "http://127.0.0.1:" + str(server.server_port)
            page.goto(url)

            def click(name):
                page.get_by_role("button", name=name, exact=True).click()

            click("新建工单")
            page.locator("#type").select_option("static")
            page.locator("#repo").fill(str(self.repo))
            page.get_by_label("需求描述").fill("测试网页")
            click("生成规格")
            click("确认规格并开发")
            click("开始开发")
            click("查看验收")
            expect(page.get_by_text("浏览器验收", exact=False).first).to_be_visible()
            click("代码变更")
            expect(page.locator(".detail pre")).to_contain_text("我的工单")
            click("设置")
            for i in range(3):
                page.locator("#rate" + str(i)).fill("1")
            click("保存设置")
            page.wait_for_timeout(350)
            self.assertEqual(e.prefs["rates"]["Codex 默认"], [1, 1, 1])
            click("工厂改进")
            click("修改规则")
            page.locator("#rule").fill("检查布局")
            click("确认启用")
            page.wait_for_timeout(350)
            self.assertEqual(e.prefs["active"], "检查布局")
            click("恢复默认")
            click("确认启用")
            page.wait_for_timeout(350)
            self.assertEqual(e.prefs["active"], "")
            self.assertEqual(
                page.request.post(url + "/api/action", data={"op": "login"}).status, 403
            )
            b.close()
        d = f.job(next(iter(e.states)))
        run = e.latest(d)

        def gh(cmd, cwd=None):
            if cmd[0] == "git" and "ls-remote" in cmd:
                return ""
            if cmd[0] == "git" and "push" in cmd:
                return ""
            if cmd[0] == "git":
                return orig(cmd, cwd)
            if "view" in cmd:
                return "main"
            if "api" in cmd:
                return f.git(self.repo, "rev-parse", "HEAD")
            if "list" in cmd:
                return ""
            self.assertIn("--draft", cmd)
            return "https://github.com/demo/test/pull/1"

        orig = delivery.execute
        with (
            patch.object(delivery, "remote", return_value="demo/test"),
            patch.object(delivery, "execute", side_effect=gh),
        ):
            self.assertTrue(delivery.publish(d, run, "demo/test").endswith("/1"))
