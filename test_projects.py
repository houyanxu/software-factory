import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

import dashboard as web
import deploy
import engine as e
import factory as f
import test_dashboard


class Projects(unittest.TestCase):
    setUp = test_dashboard.WebTest.setUp
    wait = test_dashboard.WebTest.wait

    def browser(self):
        self.enterContext(patch("sys.argv", ["dashboard.py"]))
        server = web.ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        pw = self.enterContext(sync_playwright())
        b = pw.chromium.launch(channel="chrome")
        self.addCleanup(b.close)
        page = b.new_page(viewport=dict(width=390, height=850))
        page.set_default_timeout(6000)
        page.goto(f"http://127.0.0.1:{server.server_port}/#projects")
        return page

    def ticket(self):
        job = e.action(
            dict(op="create", repo=str(self.repo), type="static", task="增加总结")
        )
        self.wait([job])
        return f.job(job)

    def test_controls(self):
        self.enterContext(patch.object(f.assurance, "require"))
        first = self.ticket()
        for d in [first, self.ticket()]:
            run = e.latest(d)
            run.mkdir()
            f.save(run / "passed.json", dict(seconds=1))
            e.change(d, "applied")
        root = deploy.folder(str(self.repo))
        root.mkdir(parents=True)
        c = dict(version="v2", job=first.name, sha="a" * 64, at="今天", action="部署")
        deploy.save(
            root,
            {},
            busy=False,
            port=18232,
            current=c,
            history=[c, dict(c, version="v1")],
        )
        page = self.browser()
        expect(page.locator(".project")).to_have_count(1)
        expect(page.locator(".project a")).to_have_attribute(
            "href", "http://127.0.0.1:18232/"
        )
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
        with patch.object(deploy, "request") as request:
            for name, confirm, version in [
                ("重新部署", "确认部署", ""),
                ("回滚", "确认回滚", "v1"),
            ]:
                page.get_by_role("button", name=name, exact=True).click()
                page.get_by_role("button", name=confirm, exact=True).click()
                expect(page.locator("dialog")).not_to_be_visible()
                request.assert_called_once_with(first, e.latest(first), version, "v2")
                request.reset_mock()
                expect(page.locator("h1")).to_have_text("项目管理")

    def test_decisions(self):
        original = self.ticket()
        page = self.browser()
        page.get_by_text("项目约定", exact=True).click()
        page.locator("#projectText").fill("只用真实数据")
        page.get_by_text("保存约定", exact=True).click()
        expect(page.locator("dialog")).not_to_be_visible()
        with self.assertRaisesRegex(ValueError, "约定"):
            e.action(dict(op="approve", id=original.name, token=f.load(original)[3]))
        f.ai.design.return_value = dict(self.plan, questions=["按什么时区？"])
        d = self.ticket()
        self.assertIn("只用真实数据", f.ai.design.call_args.args[2])
        with self.assertRaisesRegex(ValueError, "回答"):
            e.action(dict(op="approve", id=d.name, token=f.load(d)[3]))
        f.ai.design.return_value = self.plan
        page.get_by_role("button", name="工单中心").click()
        page.locator('[data-val="' + d.name + '"]').click()
        page.get_by_text("回答问题并更新规格", exact=True).click()
        page.locator("#answer0").fill("北京时间")
        page.get_by_text("重新生成", exact=True).click()
        expect(page.locator("dialog")).not_to_be_visible()
        self.wait(list(e.states))
        self.assertIn("北京时间", f.ai.design.call_args.args[0])
        latest = f.job(max(e.states))
        self.assertEqual(f.load(latest)[2]["projectRules"], "只用真实数据")

    def test_ticket_groups(self):
        first = self.ticket()
        other = self.root / "other"
        f.init(other)
        second = e.action(
            dict(op="create", repo=str(other), task="第二个项目", type="static")
        )
        self.wait([second])
        e.change(f.job(second), "failed")
        page = self.browser()
        page.get_by_role("button", name="工单中心").click()
        expect(page.locator(".job")).to_have_count(2)
        page.get_by_text("按状态", exact=True).click()
        expect(page.locator(".ticketGroup")).to_have_count(2)
        page.locator("#projectFilter").select_option(str(other))
        expect(page.locator(".job")).to_have_count(1)
        expect(page.locator(".detail")).to_contain_text("第二个项目")
        page.locator("#filter").select_option("review")
        expect(page.locator(".job")).to_have_count(0)
        expect(page.locator(".detail")).to_contain_text("没有匹配")
        page.locator("#projectFilter").select_option(str(self.repo))
        expect(page.locator(".detail")).to_contain_text(first.name)
        page.get_by_role("button", name="提出修改").click()
        page.locator("#feedback").fill("调整颜色")
        page.get_by_role("button", name="重新生成").click()
        expect(page.locator("dialog")).not_to_be_visible()
        self.wait([first.name])
        expect(page.locator(".ticketVersions")).to_contain_text("当前 V2", timeout=8000)
        expect(page.locator(".job")).to_have_count(1)
        self.assertEqual(len(e.snapshot()["jobs"]), 2)
        self.assertEqual(e.summary(first, True)["version"], 2)
        page.locator("#search").fill("不存在")
        expect(page.locator(".detail")).to_contain_text("没有匹配")
        page.locator("#search").fill("调整颜色")
        expect(page.locator(".detail")).to_contain_text(first.name)
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), 390)

    def test_old_chain_and_failed_revision(self):
        from test_prototype import SAMPLE

        f.ai.design.return_value = dict(self.plan, preview_html=SAMPLE)
        old = self.ticket()
        current = self.ticket()
        e.change(current, "review", previous=old.name)
        self.assertEqual([j["id"] for j in e.snapshot()["jobs"]], [current.name])
        with self.assertRaisesRegex(ValueError, "历史版本"):
            e.action(dict(op="approve", id=old.name, token=f.load(old)[3]))
        f.ai.design.side_effect = ValueError("模型未响应")
        self.assertEqual(
            e.action(dict(op="revise", id=current.name, text="改颜色")), current.name
        )
        self.wait([current.name])
        e.states.clear()
        e.restore()
        self.assertEqual(e.summary(current)["status"], "failed")
        self.assertEqual(e.summary(current)["version"], 3)
        self.assertEqual(len(e.snapshot()["jobs"]), 1)
        page = self.browser()
        page.get_by_role("button", name="工单中心").click()
        expect(page.locator(".ticketVersions")).to_contain_text("当前 V3")
        page.locator(".ticketVersions>summary").click()
        page.locator(".ticketVersions details summary").first.click()
        url = page.locator(".ticketVersions a").first.get_attribute("href")
        self.assertEqual(
            page.request.get(page.url.split("/#")[0].rstrip("/") + url).status, 200
        )
