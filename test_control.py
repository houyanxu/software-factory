import json
import threading
import unittest
from unittest.mock import patch
from playwright.sync_api import sync_playwright, expect

import control
import promotion
import dashboard
import engine as e
import factory as f
import test_dashboard
import metering


ask_model = f.ai.ask


class ControlTests(unittest.TestCase):
    setUp = test_dashboard.WebTest.setUp
    wait = test_dashboard.WebTest.wait

    def document(self, **changes):
        d = dict(
            op="document",
            title="购物车",
            priority="P0",
            goal="合计",
            scope="只处理税前",
            owner="产品",
            acceptance="空购物车是零",
            type="static",
            repo=str(self.repo),
            rev=0,
        )
        e.action({**d, **changes})
        return control.documents(f.RUNS)[0]

    def test_version_and_idempotent_conversion(self):
        d = self.document()
        updated = self.document(doc=d["id"], rev=1, goal="显示税前合计")
        self.assertIn("+显示税前合计", updated["diff"])
        with self.assertRaises(ValueError):
            self.document(doc=d["id"], rev=1)
        cmd = dict(op="convert", doc=d["id"], rev=2)
        job = e.action(cmd)
        self.assertEqual(e.action(cmd), job)
        self.wait([job])
        self.assertIn("空购物车是零", f.load(f.job(job))[1])
        with self.assertRaises(ValueError):
            self.document(doc=d["id"], rev=2)
        self.assertEqual(f.ai.design.call_count, 1)

    def test_model_and_snapshot(self):
        w = control.profile(f.RUNS)
        body = dict(
            op="workflow",
            rev=0,
            source=w["source"],
            reason="配置角色",
            agents={
                k: dict(model="test-model", body=v["body"])
                for k, v in w["workers"].items()
                if k != "qa"
            },
            prompts={k: v["prompt"] for k, v in w["defaults"].items() if k != "verify"},
            rounds=3,
            investigate=False,
        )
        e.action(body)
        with self.assertRaises(ValueError):
            e.action(body)
        snap = control.active(f.RUNS)
        self.assertEqual(f.ofs.edge(snap, "triage", "bug"), "spec")
        self.assertEqual(snap["rounds"], 3)
        token = metering.profile.set(snap)
        try:
            with patch.object(
                f.ai, "invoke", side_effect=lambda *args: metering.model.get()
            ):
                self.assertEqual(ask_model("规格与验收", "", None, None), "test-model")
        finally:
            metering.profile.reset(token)
        job = e.action(
            dict(op="create", type="static", task="展示", repo=str(self.repo))
        )
        self.wait([job])
        e.action(
            dict(op="workflow", rev=1, source=w["source"], reset=True, reason="还原")
        )
        self.assertEqual(control.profile(f.RUNS)["version"], w["version"])
        self.assertEqual(f.load(f.job(job))[2]["workflow"]["definition"], snap)

    def test_cancel_queue(self):
        with patch.object(e.pool, "submit") as submit:
            job = e.action(
                dict(op="create", type="static", task="展示", repo=str(self.repo))
            )
            fn, *args = submit.call_args.args
            e.action(dict(op="stop", id=job, generation=e.states[job]["generation"]))
            fn(*args)
            f.ai.design.assert_not_called()
            self.assertEqual(e.states[job]["status"], "interrupted")

    def test_promotion(self):
        req = dict(
            op="propose",
            repo=str(self.repo),
            slug="fixture/example",
            file="release.yml",
            digest="sha256:" + "a" * 64,
            environment="staging",
            reason="验收",
            actor="requestor",
        )

        def send(b):
            promotion.request(f.RUNS, b, [dict(repo=str(self.repo))])
            return promotion.ledger(f.RUNS)[0]

        with (
            patch.object(promotion.delivery, "remote", return_value=req["slug"]),
            patch.object(promotion, "gh") as gh,
        ):
            with self.assertRaises(ValueError):
                send(dict(req, environment="production"))
            r = send(req)
            with self.assertRaises(ValueError):
                send(req)
            dispatch = dict(
                op="dispatch",
                expected="pending",
                release=r["id"],
                approver="reviewer",
                confirm=r["digest"],
            )
            with self.assertRaises(ValueError):
                send(dict(dispatch, confirm="wrong"))
            gh.assert_not_called()
            r = send(dispatch)
            with self.assertRaises(ValueError):
                send(dispatch)
            gh.assert_called_once()
            result = dict(
                event="workflow_dispatch",
                head_branch="main",
                path=".github/workflows/release.yml",
                created_at=r["sent"],
                status="completed",
                conclusion="success",
                head_sha="a" * 40,
                display_title="wrong",
            )
            gh.return_value = json.dumps(result)
            sync = dict(
                op="syncRelease", expected="submitted", release=r["id"], run="456"
            )
            with self.assertRaises(ValueError):
                send(sync)
            gh.return_value = json.dumps(
                dict(result, display_title="factory-" + r["key"])
            )
            self.assertEqual(send(sync)["status"], "success")
            prod = send(dict(req, environment="production"))
            with self.assertRaises(ValueError):
                send(dict(dispatch, release=prod["id"], approver="requestor"))

    def test_studio(self):
        srv = dashboard.ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Handler)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        with patch("sys.argv", ["dashboard.py"]), sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome")
            page = browser.new_page(viewport=dict(width=390, height=850))
            page.set_default_timeout(6500)
            errors = []
            page.on("pageerror", lambda ex: errors.append(str(ex)))
            page.goto(f"http://127.0.0.1:{srv.server_port}/")

            def click(name):
                page.get_by_role("button", name=name, exact=True).click()

            expect(page.locator("h1")).to_have_text("工厂驾驶舱")
            click("需求与知识")
            click("新建需求")
            for field, value in dict(
                title="购物车",
                owner="张三",
                repo=str(self.repo),
                goal="合计",
                scope="税前",
                acceptance="空购物车为零",
            ).items():
                page.locator("#d-" + field).fill(value)
            click("保存需求")
            click("确认并生成工单")
            click("生成规格")
            expect(page.locator("h1")).to_have_text("工单中心")
            expect(page.get_by_text("确认规格并开发", exact=True)).to_be_visible()
            click("执行中心")
            click("阶段输入与产出")
            expect(page.locator("dialog")).to_contain_text("空购物车为零")
            click("完成")
            click("智能体与流程")
            click("配置工作流")
            page.locator("#reason").fill("调整轮次")
            page.locator("#rounds").select_option("3")
            click("保存并启用")
            expect(page.get_by_text("恢复基础定义", exact=True)).to_be_visible()
            self.assertEqual(control.active(f.RUNS)["rounds"], 3)
            click("发布中心")
            click("申请云端发布")
            expect(page.locator("#slug")).to_be_visible()
            self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
            self.assertEqual(errors, [])
            browser.close()
