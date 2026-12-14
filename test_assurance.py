import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import assurance as a
import factory as f


class Gate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.run = self.d / "one"
        self.out = self.run / "1"
        self.out.mkdir(parents=True)
        self.meta = dict(base="abc", config=dict(widths=[390, 1280]))
        self.plan = dict(spec="显示资讯", cases=[dict(name="显示")])
        self.rows = [dict(name="显示", width=w, errors=[]) for w in (390, 1280)]
        self.stack = dict(ready=True, restart=True, tests=2)

    def test_v3(self):
        # Sanitized replay: all UI checks passed despite missing services.
        rows = [
            dict(name=f"scenario-{i}", width=w, errors=[])
            for i in range(22)
            for w in (390, 1280)
        ]
        plan = dict(
            spec="FastAPI + PostgreSQL",
            cases=[dict(name=f"scenario-{i}") for i in range(22)],
        )
        self.assertEqual(len(rows), 44)
        with self.assertRaisesRegex(ValueError, "全栈"):
            a.assess(self.meta, "后台采集", plan, rows, "完成")
        with self.assertRaisesRegex(ValueError, "未完成"):
            a.assess(self.meta, "", dict(plan, spec="页面"), rows, "未实现后端")

    def test_missing_width(self):
        with self.assertRaisesRegex(ValueError, "设备"):
            a.assess(self.meta, "", self.plan, self.rows[:1], "完成")

    def test_failed_row(self):
        self.rows[0]["errors"] = ["false"]
        with self.assertRaisesRegex(ValueError, "失败"):
            a.assess(self.meta, "", self.plan, self.rows, "完成")

    def test_missing_database(self):
        self.meta["config"]["stack"] = True
        with self.assertRaisesRegex(ValueError, "重启"):
            a.assess(
                self.meta,
                "PostgreSQL",
                self.plan,
                self.rows,
                "完成",
                dict(self.stack, restart=False),
            )

    def test_inconsistent_rules(self):
        self.meta["config"]["stack"] = True
        with self.assertRaisesRegex(ValueError, "约定"):
            a.check_scope(
                self.meta, "FastAPI", dict(self.plan, projectRules="禁止编写后端")
            )

    def bind(self, task=""):
        self.enterContext(
            patch.object(f, "load", return_value=(self.meta, task, self.plan, "ok"))
        )
        f.save(
            self.run / "approved.json",
            dict(meta=self.meta, task=task, plan=self.plan, token="ok"),
        )
        f.save(self.out / "results.json", self.rows)
        if self.meta["config"].get("stack"):
            f.save(self.out / "stack.json", self.stack)
        data = b"candidate"
        (self.run / "change.patch").write_bytes(data)
        e = a.evidence(self.meta, task, self.plan, "ok", self.out, data)
        f.save(
            self.run / "passed.json",
            dict(
                evidence=e,
                approval="ok",
                sha256=a.sha(data),
                round=1,
                environment="isolated",
            ),
        )

    def test_tamper(self):
        self.bind()
        (self.out / "results.json").write_text("[]")
        with self.assertRaises(ValueError):
            a.require(self.d, self.run)

    def test_wrong_environment_or_patch(self):
        self.bind()
        p = self.run / "passed.json"
        f.save(p, dict(f.read(p), environment="production"))
        with self.assertRaisesRegex(ValueError, "环境"):
            a.require(self.d, self.run)
        (self.run / "change.patch").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "过期"):
            a.require(self.d, self.run)

    def test_static(self):
        self.bind()
        a.require(self.d, self.run, local=True)

    def test_stack(self):
        self.meta["config"]["stack"] = True
        self.bind("FastAPI 实时对话")
        with self.assertRaisesRegex(ValueError, "签署"):
            a.require(self.d, self.run)
        form = dict(
            actor="fixture",
            key=a.identity(self.run),
            report="only test",
            environment="test",
            digest="sha256:" + "a" * 64,
            cap="chat",
        )
        with self.assertRaises(ValueError):
            a.attest(self.d, self.run, dict(form, key="stale"))
        self.assertEqual(a.attest(self.d, self.run, form), [])
        a.require(self.d, self.run)
        with self.assertRaises(ValueError):
            a.require(self.d, self.run, local=True)

    def test_resume(self):
        from unittest.mock import Mock

        call = Mock(return_value="cached")
        for data in ("first", "first", "second"):
            a.checkpoint(self.d, "plan", data, call)
        self.assertEqual(call.call_count, 2)
