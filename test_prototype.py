import json
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

import ai
import dashboard as web
import engine as e
import factory as f
import prototype as pr
import test_dashboard

SAMPLE = """<!doctype html><html><head><title>示例</title></head><body>
<button onclick="this.textContent='已选择'">选择</button>
<span id="result"></span>
<script>fetch('/api/state').then(()=>document.querySelector('#result').textContent='unexpected').catch(()=>document.querySelector('#result').textContent='隔离生效')</script>
</body></html>"""


class ReviewTest(unittest.TestCase):
    setUp = test_dashboard.WebTest.setUp
    wait = test_dashboard.WebTest.wait

    def test_round_trip(self):
        result = ai.split_design(json.dumps(self.plan) + "\n===PREVIEW===\n" + SAMPLE)
        self.assertEqual(result["preview_html"], SAMPLE)
        with self.assertRaises(ValueError):
            ai.split_design("{}")
        with self.assertRaises(ValueError):
            pr.save(
                self.root,
                '<html><body><iframe src="https://example.org"></iframe></body></html>',
            )
        self.assertEqual(pr.save(self.root, SAMPLE), pr.digest(SAMPLE))
        self.assertEqual(pr.read(self.root), SAMPLE)

    def test_review_flow(self):
        f.ai.design.return_value = dict(self.plan, preview_html=SAMPLE)
        ticket = e.action(
            dict(op="create", repo=str(self.repo), task="新页面", type="static")
        )
        self.wait([ticket])
        d = f.job(ticket)
        self.assertEqual(e.states[ticket]["status"], "review")
        token = f.load(d)[3]
        self.assertNotIn("preview_html", f.load(d)[2])
        self.assertEqual(f.git(self.repo, "status", "--porcelain"), "")
        server = web.ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page()
            page.set_default_timeout(4500)
            page.on("pageerror", lambda err: print("error", err))
            page.on(
                "console",
                lambda msg: print(msg.text[:200]) if msg.type == "error" else None,
            )
            page.goto("http://127.0.0.1:" + str(server.server_port))

            def click(t):
                page.get_by_role("button", name=t, exact=True).first.click()

            click("工单中心")
            click("预览交互")
            click("手机")
            frame = page.frame_locator(".stageWindow iframe").frame_locator("iframe")
            expect(frame.get_by_text("隔离生效")).to_be_visible()
            frame.get_by_text("选择").click()
            expect(frame.get_by_text("已选择")).to_be_visible()
            self.assertEqual(
                page.locator(".stageWindow iframe").bounding_box()["width"], 390
            )
            click("桌面")
            self.assertGreater(
                page.locator(".stageWindow iframe").bounding_box()["width"], 800
            )
            with page.expect_download() as dl:
                page.locator("dialog").get_by_text("下载 HTML").click()
            path = self.root / "business.html"
            dl.value.save_as(path)
            offline = browser.new_page(offline=True)
            offline.goto(path.as_uri())
            offline.frame_locator("iframe").get_by_text("选择").click()
            expect(
                offline.frame_locator("iframe").get_by_text("已选择")
            ).to_be_visible()
            page.locator("dialog").get_by_text("提出修改").click()
            expect(page.locator("#feedback")).to_be_visible()
            click("关闭")
            click("预览交互")
            page.locator("dialog").get_by_text("确认规格并开发").click()
            expect(page.get_by_text("开始开发", exact=True)).to_be_visible()
            browser.close()
        revision = e.action(dict(op="revise", id=ticket, text="调整布局"))
        self.wait([revision])
        self.assertIn(SAMPLE, f.ai.design.call_args.args[2])
        self.assertNotEqual(f.load(f.job(revision))[3], token)
        self.assertEqual(revision, ticket)
        self.assertEqual(f.load(e.history(d)[0])[3], token)
        self.assertEqual(e.summary(d, True)["version"], 2)
        self.assertEqual(len(e.snapshot()["jobs"]), 1)
        with self.assertRaisesRegex(ValueError, "规格已更新"):
            e.action(dict(op="approve", id=ticket, token=token))
        with self.assertRaisesRegex(ValueError, "需求版本已更新"):
            e.action(dict(op="revise", id=ticket, version=1, text="过期"))
        pr.save(d, SAMPLE.replace("选择", "确认"))
        with self.assertRaises(ValueError):
            e.action(dict(op="approve", id=ticket, token=token))

    def test_prototype_passed_to_developer(self):
        f.ai.design.return_value = dict(self.plan, preview_html=SAMPLE)
        d = f.plan_job(
            self.repo, f.read(f.HOME / "factory.json"), "新需求", display=False
        )

        def capture(*args):
            self.assertIn(SAMPLE, args[-1])
            raise RuntimeError("captured")

        with (
            patch.object(f.ai, "develop", side_effect=capture),
            self.assertRaisesRegex(RuntimeError, "captured"),
        ):
            f.build(d, f.load(d)[3])
