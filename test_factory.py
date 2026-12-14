import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import factory as f


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(f, "RUNS", self.root / "runs"))
        self.repo = self.root / "demo"
        f.init(self.repo)
        plan = {
            "spec": "在首页展示工单",
            "cases": [
                {"name": "标题", "steps": [["goto", "/"], ["visible", "我的工单"]]},
                {
                    "name": "刷新",
                    "steps": [["goto", "/"], ["reload"], ["visible", "共 2 项"]],
                },
            ],
        }
        cfg = f.read(f.HOME / "factory.json")
        cfg["widths"] = [390]
        f.plan_job(self.repo, cfg, "创建工单列表", plan)
        self.job = next(f.RUNS.iterdir())
        self.token = f.load(self.job)[3]

    def test_flow(self):
        def edit(task, plan, work, out, feedback, context):
            (work / "index.html").write_text(
                '<meta charset="utf-8"><h1>我的工单</h1><p>共 2 项</p>'
            )
            (work / "new.js").write_text("/* new file */\n")

        with patch.object(f.ai, "develop", side_effect=edit):
            f.build(self.job, self.token)
        run = next(self.job.glob("*/passed.json")).parent
        self.assertFalse((self.repo / "new.js").exists())
        f.apply_patch(self.job, run)
        self.assertTrue((self.repo / "new.js").exists())

    def test_stale(self):
        (self.job / "task.txt").write_text("变更")
        with self.assertRaises(ValueError):
            f.build(self.job, self.token)

    def test_retry_limit(self):
        with patch.object(f.ai, "develop") as dev:
            with self.assertRaisesRegex(ValueError, "上限"):
                f.build(self.job, self.token)
            self.assertEqual(dev.call_count, 2)
        self.assertFalse(list(self.job.glob("*/change.patch")))

    def test_external_url(self):
        plan = f.load(self.job)[2]
        plan["cases"][0]["steps"][0][1] = "//remote"
        with self.assertRaises(ValueError):
            f.browser.validate(plan)

    def test_preservation_guard(self):
        from continuity import attach, combined, inspect, regressions

        (self.repo / "index.html").write_text(
            '<script>fetch("https://example.org/api");setInterval(refresh,3600000);localStorage.getItem("feed")</script>'
        )
        f.git(
            self.repo,
            "-c",
            "user.name=Tester",
            "-c",
            "user.email=t@localhost",
            "commit",
            "-am",
            "Feed",
        )
        meta = f.manifest(self.repo, f.read(f.HOME / "factory.json"))
        context, g = inspect(meta, f.RUNS)
        self.assertIn("setInterval", context)
        self.assertEqual(regressions(self.repo, g), [])
        (self.repo / "index.html").write_text("静态示例")
        self.assertEqual(len(regressions(self.repo, g)), 4)
        with self.assertRaises(ValueError):
            attach({"spec": "预置示例，无需联网"}, g)
        g["cases"] = [{"name": "原场景", "steps": [["goto", "/"], ["visible", "刷新"]]}]
        p = attach({"spec": "增量修改", "cases": []}, g)
        self.assertEqual(combined(p)["cases"][0]["name"], "回归 · 原场景")
