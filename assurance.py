"""Evidence and capability checks shared by planning, validation and promotion."""

import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import continuity

HOME = Path(__file__).parent
RULES = {
    "api": ("服务端与 API", r"fastapi|前后端|后端服务|服务端采集|后端接口|全栈"),
    "db": ("持久化与迁移", r"postgres|数据库|数据迁移"),
    "schedule": (
        "无人访问时定时采集",
        r"后台采集|无人访问|后台任务|定时采集|服务端采集",
    ),
    "model": (
        "真实模型调用、缓存和费用",
        r"deepseek|模型调用|模型切换|智能体|模型选择|模型服务",
    ),
    "chat": ("实时对话与取消", r"实时对话|流式回复|流式对话|流式输出"),
    "release": ("云端发布与恢复", r"ci/cd|云服务器|云端部署|docker compose|容器配置"),
}
FAILURE = r"未实现|未完成|未交付|暂未支持|无法实现|未能完成|not implemented|incomplete delivery"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stamp():
    return datetime.now(timezone.utc).isoformat()


def capabilities(task, plan):
    text = (
        task.split("\n原规格：")[0]
        + "\n"
        + plan["spec"]
        + "\n"
        + task.split("修改意见优先：")[-1]
    )
    return [k for k, (_, pattern) in RULES.items() if re.search(pattern, text, re.I)]


def conflict(meta, task, plan):
    caps = capabilities(task, plan)
    if caps and not meta["config"].get("stack"):
        return "当前模板仅支持前端。请切换全栈模板并重新确认范围：" + "、".join(
            RULES[c][0] for c in caps
        )
    if caps and re.search(
        "只修改 index.html|不写后端|禁止.*后端", plan.get("projectRules", "")
    ):
        return "项目约定禁止所需后端变更，请先更新项目约定"
    return ""


def check_scope(meta, task, plan):
    msg = conflict(meta, task, plan)
    if msg:
        raise ValueError(msg)


def assess(meta, task, plan, rows, summary, stack_report=None):
    check_scope(meta, task, plan)
    if re.search(FAILURE, summary, re.I):
        raise ValueError("交付报告含未完成项，请核实交付差异")
    if not rows or any(r.get("errors") != [] for r in rows):
        raise ValueError("验收缺失或失败")
    expected = Counter(
        (w, c["name"])
        for w in meta["config"]["widths"]
        for c in continuity.combined(plan)["cases"]
    )
    actual = Counter((r["width"], r["name"]) for r in rows)
    if not expected or expected - actual:
        raise ValueError("缺少必需的场景或设备证据")
    if meta["config"].get("stack") and not (
        stack_report
        and stack_report.get("tests", 0) > 0
        and stack_report.get("ready")
        and stack_report.get("restart")
    ):
        raise ValueError("全栈执行、数据库或重启证据不足")


def evidence(meta, task, plan, token, out, patch):
    def read(p):
        return json.loads(p.read_text())

    summary = out / "summary.md"
    report = out / "results.json"
    stack = out / "stack.json"
    rows = read(report)
    files = [report]
    if summary.exists():
        files.append(summary)
    if stack.exists():
        files.append(stack)
    for row in rows:
        if row.get("shot"):
            shot = out / row["shot"]
            if shot.resolve().parent != out.resolve() or not shot.is_file():
                raise ValueError("截图证据不存在")
            files.append(shot)
    if plan.get("workflow"):
        code = out / "code-review.json"
        if (
            not summary.is_file()
            or not summary.read_text().strip()
            or not code.is_file()
            or read(code).get("verdict") != "pass"
        ):
            raise ValueError("缺少交付说明或独立代码评审未通过")
        files.append(code)
    assess(
        meta,
        task,
        plan,
        rows,
        summary.read_text() if summary.exists() else "",
        read(stack) if stack.exists() else None,
    )
    return dict(
        schema=1,
        environment="isolated",
        approval=token,
        sha256=sha(patch),
        base=meta["base"],
        files={p.name: sha(p.read_bytes()) for p in files},
        testVersion=sha(
            (HOME / "browser.py").read_bytes()
            + (HOME / "assurance.py").read_bytes()
            + (HOME / "stack_runner.py").read_bytes()
            + (HOME / "continuity.py").read_bytes()
        ),
        checks=len(rows),
    )


def isolated(d, run, local=False):
    import factory as f

    meta, task, plan, token = f.load(d)
    check_scope(meta, task, plan)
    if local and meta["config"].get("stack"):
        raise ValueError("全栈应用请使用容器发布流程，静态部署已禁用")
    approved = f.read(run / "approved.json")
    if approved != dict(meta=meta, task=task, plan=plan, token=token):
        raise ValueError("批准的需求、版本或基线已变化")
    passed = f.read(run / "passed.json")
    patch = (run / "change.patch").read_bytes()
    if not patch or passed["approval"] != token or passed["sha256"] != sha(patch):
        raise ValueError("审批或补丁已过期")
    out = run / str(int(passed["round"]))
    if not (out / "results.json").exists():
        raise ValueError("缺少原始验证报告")
    if "evidence" not in passed:
        # Legacy local web jobs are reviewable but require a new verification for promotion.
        raise ValueError("历史候选没有绑定证据，请重新验收后交付")
    if passed["evidence"] != evidence(meta, task, plan, token, out, patch):
        raise ValueError("证据、测试版本或目标环境已变化，请复验")
    if passed.get("environment") != "isolated":
        raise ValueError("环境不匹配")


def obligations(task, plan):
    return [k for k in capabilities(task, plan) if k not in ("api", "db")]


def signoffs(run):
    path = run / "signoffs.json"
    return json.loads(path.read_text()) if path.exists() else {}


def identity(run):
    data = json.loads((run / "passed.json").read_text())
    return sha(json.dumps(data, sort_keys=True).encode())


def pending(run, task, plan):
    records = signoffs(run)
    key = identity(run)
    return [c for c in obligations(task, plan) if records.get(c, {}).get("key") != key]


def attest(d, run, body):
    import factory as f

    isolated(d, run)
    _, task, plan, _ = f.load(d)
    cap = body["cap"]
    if body["key"] != identity(run) or cap not in pending(run, task, plan):
        raise ValueError("候选已更新或验收已登记")
    details = {k: body[k].strip() for k in ("actor", "report", "environment", "digest")}
    if not all(1 <= len(v) <= 2000 for v in details.values()) or not re.fullmatch(
        r"sha256:[0-9a-f]{64}", details["digest"]
    ):
        raise ValueError("请填写签署人、预发环境、镜像摘要和实测报告")
    records = signoffs(run)
    if any(
        r["key"] == body["key"]
        and (
            r["digest"] != details["digest"]
            or r["environment"] != details["environment"]
        )
        for r in records.values()
    ):
        raise ValueError("环境或制品不一致，请重新验收")
    records[cap] = dict(**details, key=body["key"], at=stamp())
    tmp = run / "signoffs.tmp"
    f.save(tmp, records)
    tmp.replace(run / "signoffs.json")
    return pending(run, task, plan)


def require(d, run, local=False):
    import factory as f

    isolated(d, run, local)
    _, task, plan, _ = f.load(d)
    missing = pending(run, task, plan)
    if missing:
        raise ValueError(
            "缺少预发实测签署 · " + "、".join(RULES[k][0] for k in missing)
        )


def matrix(d, run, meta, task, plan):
    import factory as f

    result = {
        "conflict": conflict(meta, task, plan),
        "stack": bool(meta["config"].get("stack")),
        "rows": [],
        "blocked": "",
    }
    passed = run / "passed.json"
    current = False
    if passed.exists():
        try:
            isolated(d, run)
            result["key"] = identity(run)
            result["pending"] = pending(run, task, plan)
            result["signoffs"] = signoffs(run)
            result["verifiedAt"] = f.read(passed).get("verifiedAt")
            result["sha"] = f.read(passed)["sha256"]
            current = True
        except Exception as exc:
            result["blocked"] = str(exc)[:240]
    reports = sorted(run.glob("*/results.json"))
    rows = (
        f.read(run / str(f.read(passed)["round"]) / "results.json")
        if current
        else f.read(reports[-1])
        if reports
        else []
    )
    for i, c in enumerate(continuity.combined(plan)["cases"]):
        matches = [r for r in rows if r["name"] == c["name"]]
        ok = (
            bool(matches)
            and all(not r["errors"] for r in matches)
            and {r["width"] for r in matches} == set(meta["config"]["widths"])
        )
        result["rows"].append(
            dict(
                id=f"UI-{i + 1}",
                name=c["name"],
                owner="QA",
                method="浏览器",
                state=("通过" if current else "待验证")
                if ok
                else ("失败" if matches else "待验证"),
            )
        )
    for k in capabilities(task, plan):
        result["rows"].append(
            dict(
                id=k,
                name=RULES[k][0],
                owner="发布负责人" if k == "release" else "工程负责人",
                method="预发实测" if k not in ("api", "db") else "集成测试",
                state=("待人工确认" if k in result["pending"] else "通过")
                if current
                else "待验证",
            )
        )
    result["rows"].append(
        dict(
            id="review",
            name="实施与范围一致",
            owner="独立评审",
            method="补丁与报告",
            state="通过" if current else "待验证",
        )
    )
    result["ready"] = current and not result.get("pending")
    return result


def checkpoint(d, stage, inputs, compute):
    import metering

    key = sha(json.dumps(inputs, sort_keys=True, ensure_ascii=False).encode())
    path = d / ("checkpoint-" + stage + ".json")
    if path.exists():
        old = json.loads(path.read_text())
        if old["key"] == key:
            metering.notify.get()(stage + " · 输入未改变，恢复阶段结果")
            return old["value"]
    value = compute()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(key=key, value=value), ensure_ascii=False))
    tmp.replace(path)
    return value
