"""Manual GitHub Actions dispatch bound to a repository, workflow and immutable image."""

import json
import re
import threading
import subprocess
from pathlib import Path
import assurance
import control
import delivery


lock = threading.Lock()


def gh(*args):
    p = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=25)
    if p.returncode:
        raise ValueError("GitHub 操作失败，请检查登录、工作流与仓库权限")
    return p.stdout.strip()


def workflow(repo, slug, name):
    if (
        not re.fullmatch(r"[a-zA-Z0-9_-][\w.-]*/[\w.-]+", slug)
        or delivery.remote(Path(repo)) != slug
    ):
        raise ValueError("目标仓库与 origin 不一致")
    if not re.fullmatch(r"[A-Za-z0-9_-][\w.-]*\.ya?ml", name):
        raise ValueError("请填写工作流文件名")
    return name


def ledger(root):
    return control.read(root / "releases.json", [])


def request(root, b, projects):
    path = root / "releases.json"
    rows = ledger(root)
    if b["op"] == "propose":
        repo = b["repo"]
        if repo not in {p["repo"] for p in projects}:
            raise ValueError("未知项目")
        slug = b["slug"]
        name = workflow(repo, slug, b["file"])
        digest = b["digest"]
        if not re.fullmatch("sha256:[0-9a-f]{64}", digest):
            raise ValueError("需要完整镜像摘要")
        stage = b["environment"]
        if stage not in ("staging", "production"):
            raise ValueError("未知环境")
        key = assurance.sha(json.dumps([slug, name, digest, stage]).encode())
        if any(
            r.get("identity", r["key"]) == key
            and (
                r["status"] not in ("rejected", "failed", "success")
                or (stage == "production" and r["status"] == "success")
            )
            for r in rows
        ):
            raise ValueError("相同制品已申请，请先核对历史记录")
        if stage == "production" and not any(
            r["status"] == "success"
            and r["environment"] == "staging"
            and (r["slug"], r["file"], r["digest"]) == (slug, name, digest)
            for r in rows
        ):
            raise ValueError("同一制品缺少成功预发记录")
        rows.insert(
            0,
            dict(
                id=assurance.stamp(),
                repo=repo,
                slug=slug,
                file=name,
                digest=digest,
                environment=stage,
                identity=key,
                key=assurance.sha((key + assurance.stamp()).encode()),
                status="pending",
                reason=control.field(b, "reason", 500),
                actor=control.field(b, "actor", 80),
            ),
        )
    else:
        r = next((x for x in rows if x["id"] == b["release"]), None)
        if not r or b["expected"] != r["status"]:
            raise ValueError("状态已变化")
        if b["op"] == "reject" and r["status"] == "pending":
            r.update(status="rejected", note=control.field(b, "note", 500))
        elif b["op"] == "dispatch" and r["status"] == "pending":
            workflow(r["repo"], r["slug"], r["file"])
            if b["confirm"] != r["digest"]:
                raise ValueError("制品摘要不一致")
            actor = control.field(b, "approver", 80)
            if (
                r["environment"] == "production"
                and actor.casefold() == r["actor"].casefold()
            ):
                raise ValueError("生产需要另一位审批人")
            if r["environment"] == "production":
                env = json.loads(
                    gh("api", f"repos/{r['slug']}/environments/production")
                )
                if not any(
                    rule.get("type") == "required_reviewers"
                    and rule.get("reviewers")
                    and rule.get("prevent_self_review")
                    for rule in env.get("protection_rules", [])
                ):
                    raise ValueError(
                        "请在 GitHub production 环境配置独立审批并禁止自审"
                    )
                head = gh("api", f"repos/{r['slug']}/commits/main", "--jq", ".sha")
                if not any(
                    x.get("commit") == head
                    and x["environment"] == "staging"
                    and x["status"] == "success"
                    and (x["slug"], x["file"], x["digest"])
                    == (r["slug"], r["file"], r["digest"])
                    for x in rows
                ):
                    raise ValueError("主分支已变化，需要对当前版本重新预发")
                r["expectedCommit"] = head
            r.update(status="submitted", approver=actor, sent=assurance.stamp())
            control.save(path, rows)
            try:
                gh(
                    "workflow",
                    "run",
                    r["file"],
                    "--repo",
                    r["slug"],
                    "--ref",
                    "main",
                    "-f",
                    "environment=" + r["environment"],
                    "-f",
                    "digest=" + r["digest"],
                    "-f",
                    "request_id=" + r["key"],
                )
            except Exception:
                r.update(status="unknown")
                control.save(path, rows)
                raise ValueError(
                    "未确认是否触发，请到 GitHub 查询运行记录，禁止重复提交"
                )
        elif b["op"] == "syncRelease" and r["status"] in (
            "submitted",
            "unknown",
            "in_progress",
        ):
            workflow(r["repo"], r["slug"], r["file"])
            runid = str(b["run"])
            if not runid.isdigit() or r.get("run", runid) != runid:
                raise ValueError("运行编号不匹配")
            data = json.loads(gh("api", f"repos/{r['slug']}/actions/runs/{runid}"))
            if (
                data["event"] != "workflow_dispatch"
                or (r.get("expectedCommit") and data["head_sha"] != r["expectedCommit"])
                or data["head_branch"] != "main"
                or data["path"] != ".github/workflows/" + r["file"]
                or data["display_title"] != "factory-" + r["key"]
                or data["created_at"][:19] < r["sent"][:19]
            ):
                raise ValueError("GitHub 运行不属于这次发布")
            state = (
                "in_progress"
                if data["status"] != "completed"
                else "success"
                if data["conclusion"] == "success"
                else "failed"
            )
            r.update(status=state, run=runid, commit=data["head_sha"])
        else:
            raise ValueError("该状态不接受此操作")
    control.save(path, rows)
