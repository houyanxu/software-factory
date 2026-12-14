import shutil
import unittest
from unittest.mock import patch

import yaml

import engine as e
import factory as f
import ofs
import test_dashboard


class FactoryProfile(unittest.TestCase):
    setUp = test_dashboard.WebTest.setUp
    wait = test_dashboard.WebTest.wait

    def ticket(self, task="给真实资讯增加双语标题"):
        job = e.action(dict(op="create", repo=str(self.repo), task=task, type="static"))
        self.wait([job])
        return f.job(job)

    def test_schema_and_gate(self):
        root = self.root / "blueprint"
        shutil.copytree(ofs.ROOT, root, ignore=shutil.ignore_patterns(".git"))
        src = root / "factory.yaml"
        data = yaml.safe_load(src.read_text())
        stages = data["blueprint"]["stages"]
        stages["triage"]["to"][-1]["stage"] = "spec"
        del stages["investigate"]
        src.write_text(yaml.safe_dump(data))
        self.assertEqual(ofs.edge(ofs.compile_factory(root), "triage", "bug"), "spec")
        del stages["review"]["gates"]
        src.write_text(yaml.safe_dump(data))
        with self.assertRaisesRegex(ValueError, "人工确认"):
            ofs.compile_factory(root)
        data["schemaVersion"] = "v1alpha1"
        src.write_text(yaml.safe_dump(data))
        with self.assertRaisesRegex(ValueError, "OFS"):
            ofs.compile_factory(root)

    def test_inquiry(self):
        f.ai.triage.return_value = dict(
            route="inquiry", summary="尚无部署记录", questions=[]
        )
        d = self.ticket("为何没有上线？")
        self.assertEqual(e.summary(d, True)["status"], "answered")
        f.ai.design.assert_not_called()
        f.ai.audit.assert_not_called()
        with self.assertRaises(ValueError):
            e.action(dict(op="approve", id=d.name, token=""))

    def test_clarify(self):
        f.ai.triage.return_value = dict(
            route="clarify", summary="目标不明", questions=["调查还是修改？"]
        )
        d = self.ticket()
        self.assertEqual(e.summary(d)["status"], "clarify")
        with self.assertRaises(ValueError):
            e.action(dict(op="revise", id=d.name, answers=[], text=""))
        f.ai.triage.return_value = dict(
            route="change", summary="实施变更", questions=[]
        )
        j = e.action(dict(op="revise", id=d.name, answers=["修改"], text=""))
        self.wait([j])
        self.assertIn("修改", f.ai.design.call_args.args[0])

    def test_independent_veto(self):
        f.ai.design.return_value = dict(
            self.plan, spec="采用本地预置示例数据，无需联网或构建，不承诺实时更新。"
        )
        f.ai.audit.return_value = dict(
            verdict="revise", summary="丢失真实数据", questions=["如何保留自动更新？"]
        )
        d = self.ticket()
        self.assertEqual(f.load(d)[2]["workflow"]["review"]["verdict"], "revise")
        with self.assertRaisesRegex(ValueError, "回答"):
            e.action(dict(op="approve", id=d.name, token=f.load(d)[3]))

    def test_fail_closed(self):
        f.ai.audit.return_value = dict(
            verdict="pass", summary="可以", questions=[], cases=[]
        )
        d = self.ticket()
        self.assertEqual(e.summary(d)["status"], "failed")
        self.assertFalse((d / "plan.json").exists())

    def test_pinned_bug_review(self):
        f.ai.triage.return_value = dict(route="bug", summary="修复", questions=[])
        with patch.object(f.ai, "investigate", return_value="核对数据源") as inspect:
            d = self.ticket()
            inspect.assert_called_once()
        plan = f.load(d)[2]
        self.assertIn("核对数据源", plan["workflow"]["investigation"])

        def capture(task, public, *args):
            self.assertNotIn("workflow", public)
            self.assertNotIn("刷新保留标题", str(public))
            raise RuntimeError("captured")

        with (
            patch.object(
                ofs, "compile_factory", side_effect=AssertionError("应使用快照")
            ),
            patch.object(f.ai, "develop", side_effect=capture),
            self.assertRaisesRegex(RuntimeError, "captured"),
        ):
            f.build(d, f.load(d)[3])

    def test_live_feed_regression_even_when_reviewer_passes(self):
        (self.repo / "index.html").write_text(
            '<script>fetch("https://dev.to/api/articles?tag=ai&per_page=60");setInterval(refresh,3600000)</script>'
        )
        f.git(
            self.repo,
            "-c",
            "user.name=Tester",
            "-c",
            "user.email=test@example.org",
            "commit",
            "-am",
            "Live feed",
        )
        f.ai.design.return_value = dict(
            self.plan, spec="采用本地预置示例数据，无需联网或构建，不承诺实时更新。"
        )
        d = self.ticket()
        f.ai.audit.assert_called_once()
        self.assertEqual(e.summary(d)["status"], "failed")
        self.assertIn("联网功能冲突", e.summary(d)["events"][-1][1])
        self.assertFalse((d / "plan.json").exists())
        f.ai.design.return_value = dict(self.plan, spec="保留真实资讯来源与刷新")
        next_job = self.ticket()
        plan = f.load(next_job)[2]
        (self.repo / "index.html").write_text("仅示例数据")
        errors = f.continuity.regressions(self.repo, plan["preserve"])
        self.assertTrue(any("数据源" in msg for msg in errors))
        self.assertTrue(any("周期更新" in msg for msg in errors))
