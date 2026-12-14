import hashlib
import json
import math
import re
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import control
import promotion
import delivery
import deploy
import factory as f
import metering
import prototype

lock = threading.RLock()
pool = ThreadPoolExecutor(2)
settings_path = f.RUNS / "preferences.json"
prefs = (
    f.read(settings_path)
    if settings_path.exists()
    else dict(rates={}, rules=[], active="", default="")
)
states = {}


def now():
    return time.strftime("%H:%M:%S")


def store(path, obj):
    tmp = path.with_suffix(".tmp")
    f.save(tmp, obj)
    tmp.replace(path)


def change(d, status, line="", **kw):
    with lock:
        s = states[d.name]
        s.update(status=status, **kw)
        if line:
            s["events"].append([now(), line])
        store(d / "web.json", s)


def register(d, kind="job", **kw):
    states[d.name] = dict(
        kind=kind, events=[], model=prefs["default"], rule=prefs["active"], **kw
    )
    change(d, "ready", "工单已建立")


def latest(d):
    return next(
        iter(sorted((x.parent for x in d.glob("*/approved.json")), reverse=True)),
        d / "run1",
    )


def restore(readonly=False):
    f.RUNS.mkdir(exist_ok=True)
    if not readonly:
        deploy.restore()
    for p in f.RUNS.glob("*/web.json"):
        d = p.parent
        s = states[d.name] = f.read(p)
        if not readonly and s["status"] in ("running", "queued"):
            change(d, "interrupted", "上次进程结束，未自动重跑付费任务")


def ident(text):
    if not re.fullmatch(r"[\w./:-]{0,90}", text):
        raise ValueError("模型名格式有误")
    return text


def runner(d, action, generation=None):
    with lock:
        s = states[d.name]
        if generation is not None and (
            generation != s.get("generation") or s["status"] != "queued"
        ):
            return
        change(d, "running")
    profile = metering.profile.set({})
    benchmark = metering.benchmark.set(s.get("kind") == "benchmark")
    cancel = metering.cancel.set(lambda: s.get("stopping", False))
    a = metering.model.set(s["model"])
    b = metering.rule.set(s["rule"])
    c = metering.notify.set(lambda x: change(d, "running", x))
    try:
        change(
            d,
            "running",
            {
                "plan": "检查工厂定义并分析请求",
                "build": "开始开发",
                "pr": "创建 GitHub 草稿",
                "verify": "复验浏览器场景",
            }[action],
        )
        if action == "plan":
            route = f.generate(d, display=False)
            metering.check()
            if route == "inquiry":
                change(d, "answered", "已回答，未进入开发")
            elif route == "clarify":
                change(d, "clarify", "请先明确需求范围")
            else:
                change(
                    d,
                    "review",
                    "等待回答问题"
                    if f.read(d / "plan.json").get("questions")
                    else "规格已通过独立评审，等待人工确认",
                )
        elif action == "verify":
            out = d / ("verify-" + f.stamp())
            out.mkdir()
            meta, _, plan, _ = f.load(d)
            if f.verify(Path(meta["repo"]), meta["config"], out, plan):
                raise ValueError("场景未通过")
            change(d, "verified", "浏览器复验通过")
        else:
            if action == "build":
                f.build(d, s["token"])
                with lock:
                    metering.check()
                    s["delivering"] = True
                _, task, plan, _ = f.load(d)
                if f.assurance.obligations(task, plan):
                    change(d, "evidence", "隔离环境已通过，等待真实环境逐项验收")
                    return
                change(d, "running", "全部检查通过，补丁已生成")
                if s.get("autoDeploy") and not (d / "superseded.json").exists():
                    try:
                        deploy.request(d, latest(d), auto=True)
                    except Exception as exc:
                        change(d, "running", "未自动部署 · " + str(exc))
            if s.get("publish"):
                change(d, "running", "提交 GitHub 草稿")
                pr = delivery.publish(d, latest(d), s["publish"])
                change(d, "passed", "草稿已创建", pr=pr)
            else:
                change(d, "passed", "验收通过")
    except InterruptedError as e:
        change(d, "interrupted", str(e), stopping=False)
    except Exception as e:
        status = (
            "pr_failed"
            if (latest(d) / "passed.json").exists() and s.get("publish")
            else "failed"
        )
        change(d, status, str(e)[:800])
    finally:
        metering.profile.reset(profile)
        metering.cancel.reset(cancel)
        metering.benchmark.reset(benchmark)
        metering.model.reset(a)
        metering.rule.reset(b)
        metering.notify.reset(c)


def enqueue(d, action):
    generation = f.stamp()
    change(
        d,
        "queued",
        "加入执行队列",
        action=action,
        generation=generation,
        stopping=False,
        delivering=False,
    )
    pool.submit(runner, d, action, generation)


def create(meta, task):
    d = f.RUNS / f.stamp()
    d.mkdir(parents=True)
    f.save(d / "project.json", meta)
    (d / "task.txt").write_text(task)
    register(d)
    enqueue(d, "plan")
    return d.name


def parent_ticket(d):
    """Read old Web links and exact terminal revision records, never fuzzy titles."""
    state = states.get(d.name)
    if state is None and (d / "web.json").is_file():
        state = f.read(d / "web.json")
    parent = (state or {}).get("previous") or (state or {}).get("imported")
    meta = f.read(d / "project.json")
    if parent:
        prior = f.RUNS / parent
        if (
            prior.parent == f.RUNS
            and prior.name < d.name
            and (prior / "project.json").is_file()
            and f.read(prior / "project.json")["repo"] == meta["repo"]
        ):
            return prior
    if (state is None or (state.get("kind") == "job" and not parent)) and d.name[
        :1
    ].isdigit():
        text = (d / "task.txt").read_text()
        if "\n以下修改优先：" in text:
            for plan in sorted(f.RUNS.glob("*/plan.json"), reverse=True):
                prior = plan.parent
                if (
                    prior.name >= d.name
                    or (prior / "web.json").exists()
                    or not (prior / "project.json").exists()
                ):
                    continue
                if f.read(prior / "project.json") == meta and text.startswith(
                    (prior / "task.txt").read_text()
                    + "\n原规格："
                    + f.read(plan)["spec"]
                    + "\n以下修改优先："
                ):
                    return prior


def history(d):
    lineage = []
    while d:
        lineage.append(d)
        d = parent_ticket(d)
    paths = []
    for ticket in reversed(lineage):
        paths.extend(
            sorted(
                p
                for p in (ticket / "revisions").glob("[0-9]*")
                if (p / "task.txt").is_file()
            )
        )
        paths.append(ticket)
    return paths[:-1]


def history_item(path):
    plan = f.read(path / "plan.json") if (path / "plan.json").exists() else {}
    route = (
        f.read(path / "routing.json")["triage"]
        if (path / "routing.json").exists()
        else {}
    )
    return dict(
        task=(path / "task.txt").read_text(),
        spec=plan.get("spec", route.get("summary", "")),
        questions=plan.get("questions", route.get("questions", [])),
        prototype=(path / prototype.FILE).exists(),
        stamp=(
            f.read(path / "web.json").get("updated", path.parent.parent.name)
            if path.parent.name == "revisions" and (path / "web.json").exists()
            else path.name
        ),
    )


def revise(d, meta, task):
    # Keep one active directory, with a read-only snapshot before changing any input.
    preview = (
        prototype.read(d, f.load(d)[2].get("prototype"))
        if (d / prototype.FILE).exists()
        else None
    )
    versions = d / "revisions"
    versions.mkdir(exist_ok=True)
    stamp = f.stamp()
    temp = versions / ("." + stamp)
    temp.mkdir()
    for file in d.iterdir():
        if file.is_file() and not file.is_symlink():
            shutil.copy2(file, temp / file.name)
    archive = versions / stamp
    temp.rename(archive)
    try:
        store(d / "project.json", meta)
        (d / "task.txt").write_text(task)
        if preview:
            (d / "previous.txt").write_text(preview)
        for name in (
            "routing.json",
            "plan.json",
            "review.md",
            prototype.FILE,
            "plan.log",
            "plan.usage.json",
            "audit.log",
            "audit.usage.json",
            "triage.log",
            "triage.usage.json",
            "investigate.log",
            "investigate.usage.json",
        ):
            (d / name).unlink(missing_ok=True)
    except Exception:
        for file in archive.iterdir():
            shutil.copy2(file, d / file.name)
        if not (archive / "previous.txt").exists():
            (d / "previous.txt").unlink(missing_ok=True)
        archive.rename(temp)
        raise
    if d.name not in states:
        register(d)
    change(
        d,
        "ready",
        f"需求更新至 V{len(history(d)) + 1}",
        updated=stamp,
        rule=prefs["active"],
    )
    enqueue(d, "plan")
    return d.name


def benchmark(source, models, candidate):
    meta, task, plan, token = f.load(source)
    f.ofs.check_gate(plan)
    if meta["config"] not in (
        f.read(f.HOME / "factory.json"),
        f.read(f.HOME / "vite.json"),
    ):
        raise ValueError("该工单的运行配置不支持评测")
    if meta != f.manifest(Path(meta["repo"]), meta["config"]):
        raise ValueError("基线已变化，无法公平比较")
    if not 1 <= len(models) <= 3:
        raise ValueError("每次限 1–3 组")
    models = [ident(m.strip()) for m in models]
    if candidate and (len(models) != 2 or models[0] != models[1]):
        raise ValueError("对照评测需要相同模型")
    group = f.stamp()
    jobs = []
    for i, m in enumerate(models):
        d = f.RUNS / f.stamp()
        d.mkdir()
        for name in ["task.txt", "plan.json", "project.json"]:
            shutil.copyfile(source / name, d / name)
        if plan.get("prototype"):
            shutil.copyfile(source / prototype.FILE, d / prototype.FILE)
        register(
            d,
            "benchmark",
            variant=("candidate" if i else "base") if candidate else "",
            source=source.name,
            group=group,
            token=token,
        )
        states[d.name].update(
            model=m, rule=candidate if candidate and i else prefs["active"]
        )
        enqueue(d, "build")
        jobs.append(d.name)
    return jobs


@lru_cache(1024)
def old_usage(p, mtime):
    return metering.collect(
        p, "规格" if p.name == "plan.log" else "开发", time.monotonic(), True
    )


def usage(d):
    result = []
    for log in [
        d / "plan.log",
        d / "triage.log",
        d / "investigate.log",
        d / "audit.log",
        d / "prototype-demo/plan.log",
        *d.glob("*/*/developer.log"),
        *d.glob("*/*/inspection.log"),
    ]:
        path = log.with_suffix(".usage.json")
        if path.exists():
            u = f.read(path)
        elif log.is_file():
            u = old_usage(log, log.stat().st_mtime_ns)
            if u["total"] is None:
                continue
        else:
            continue
        result.append(dict(u, usd=metering.cost(u, prefs["rates"])))
    return result


def summary(d, detail=False):
    meta = f.read(d / "project.json")
    planfile = d / "plan.json"
    run = latest(d)
    passed = (run / "passed.json").exists()
    state = states.get(
        d.name,
        dict(
            kind="legacy",
            events=[],
            status="passed"
            if passed
            else ("review" if planfile.exists() else "planning"),
        ),
    )
    if d.name in ("sample", "console"):
        reports = sorted(d.glob("verify-*/results.json"))
        state = dict(
            state,
            status="verified"
            if reports and all(not x["errors"] for x in f.read(reports[-1]))
            else "planning",
        )
    if (d / "web.json").is_file() and d.name not in states:
        state = f.read(d / "web.json")
    if (d / "superseded.json").is_file():
        state = dict(state, status="superseded")
    item = dict(
        state,
        id=d.name,
        task=(d / "task.txt").read_text(),
        project=Path(meta["repo"]).name,
        repo=meta["repo"],
        usage=usage(d),
        passed=passed and state["status"] != "evidence",
    )
    item["stack"] = bool(meta["config"].get("stack"))
    if passed and item["passed"]:
        try:
            f.assurance.require(d, run)
        except Exception as exc:
            item["passed"] = False
            item["hold"] = str(exc)[:240]
            if item["status"] in ("passed", "pr_failed"):
                item["status"] = "unverified"
    if any(x.get("imported") == d.name for x in states.values()):
        item["status"] = "copied"
    item["seconds"] = f.read(run / "passed.json")["seconds"] if passed else None
    if state["status"] == "running":
        logs = (
            sorted(d.glob("*/*/developer.log"))
            or [
                p
                for p in (
                    d / "triage.log",
                    d / "investigate.log",
                    d / "plan.log",
                    d / "audit.log",
                )
                if p.is_file()
            ]
            or [d / "plan.log"]
        )
        if logs[-1].exists():
            with logs[-1].open("rb") as log:
                log.seek(max(0, logs[-1].stat().st_size - 64000))
                for line in reversed(log.readlines()):
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if event.get("type") == "error":
                        item["activity"] = "模型连接重试中"
                        break
                    if event.get("type", "").startswith("item."):
                        item["activity"] = {
                            "file_change": "编辑项目文件",
                            "command_execution": "执行开发命令",
                            "agent_message": "整理交付说明",
                        }.get(event.get("item", {}).get("type"), "处理模型响应")
                        break
    if item.get("kind") == "benchmark" and not passed and item["status"] == "failed":
        item["seconds"] = round(sum(u.get("seconds", 0) for u in item["usage"]), 1)
    if (d / "routing.json").exists():
        record = f.read(d / "routing.json")
        item["factoryVersion"] = record["version"][:12]
        item["route"] = record["triage"]["route"]
        if planfile.exists():
            item["verdict"] = (
                f.read(planfile).get("workflow", {}).get("review", {}).get("verdict")
            )
    versions = history(d)
    item["version"] = len(versions) + 1
    item["priorIds"] = [p.name for p in versions if p.parent == f.RUNS]
    item["usage"] = [u for p in versions for u in usage(p)] + item["usage"]
    if item["kind"] == "benchmark" and planfile.exists():
        item["baseline"] = f.assurance.sha(
            json.dumps([meta, f.read(planfile)], sort_keys=True).encode()
        )
    if not detail:
        return item
    item["history"] = [history_item(p) for p in versions]
    if versions:
        item["originalTask"] = item["history"][0]["task"]
    if item["kind"] == "job":
        item["deployment"] = deploy.info(meta["repo"])
    item.update(meta=meta, remote=delivery.remote(Path(meta["repo"])), results=[])
    if (d / "routing.json").exists():
        item["routing"] = f.read(d / "routing.json")["triage"]
    if planfile.exists():
        try:
            _, _, item["plan"], item["token"] = f.load(d)
            item["matrix"] = f.assurance.matrix(
                d, run, meta, item["task"], item["plan"]
            )
            item["rulesChanged"] = item["plan"].get(
                "projectRules", ""
            ) != f.project_rules(meta["repo"])
            if (d / prototype.FILE).exists():
                item["prototype"] = prototype.digest(
                    prototype.read(d, item["plan"].get("prototype"))
                )[:10]
        except Exception as e:
            item["invalid"] = str(e)
    for p in sorted([*run.glob("*/results.json"), *d.glob("verify-*/results.json")]):
        for row in f.read(p):
            item["results"].append(dict(row, folder=str(p.parent.relative_to(d))))
    if passed:
        item["diff"] = (run / "change.patch").read_text(errors="replace")[:60000]
    return item


def suggestions():
    stats = {}
    for path in f.RUNS.glob("*/*/*/results.json"):
        for row in f.read(path):
            for error in row["errors"]:
                rule = (
                    "对筛选后消失的控件，先验证操作后的列表与刷新状态，不依赖原控件继续存在。"
                    if "check" in error
                    else "移动端使用可收缩布局，长文本允许断行，提交前在 390px 下检查横向溢出。"
                    if "溢出" in error
                    else "确保交互元素使用原生按钮或关联标签，无障碍名称与规格逐字匹配，不把计数拼入控件名。"
                    if "Locator" in error or "locator" in error
                    else "每个场景从新浏览器会话开始，避免依赖前一个场景留下的数据，核对初始状态与持久化行为。"
                )
                record = stats.setdefault(
                    rule,
                    dict(
                        rule=rule,
                        count=0,
                        knowledge=[],
                        source=path.relative_to(f.RUNS).parts[0],
                        error=error[:160],
                    ),
                )
                record["count"] += 1
    return sorted(stats.values(), key=lambda x: -x["count"])


def comparisons(jobs):
    groups = {}
    for job in jobs:
        if job.get("variant"):
            groups.setdefault(job["group"], {})[job["variant"]] = job
    results = []
    for group, pair in groups.items():
        if len(pair) != 2:
            continue
        a, b = pair["base"], pair["candidate"]

        def total(j):
            amounts = [u.get("total") for u in j["usage"]]
            return sum(amounts) if amounts and None not in amounts else None

        verdict = "等待两次运行结束"
        comparable = a.get("baseline") == b.get("baseline")
        if not comparable:
            verdict = "源码或验收条件不同，禁止直接比较"
        elif b["status"] == "failed":
            verdict = "候选未通过，请保留原规则"
        elif b["passed"] and a["status"] == "failed":
            verdict = "仅候选通过，请复核失败原因后再启用"
        elif b["passed"] and a["passed"]:
            verdict = "两组均通过"
            if total(a) and total(b):
                verdict += f"，候选 Token 变化 {(total(b) / total(a) - 1):+.1%}"
            costs = [[u.get("usd") for u in j["usage"]] for j in (a, b)]
            if all(c and None not in c for c in costs):
                verdict += f"，估算费用变化 {sum(costs[1]) - sum(costs[0]):+.4f} 美元"
            verdict += f"，耗时变化 {b['seconds'] - a['seconds']:+.1f} 秒"
        results.append(
            dict(
                group=group,
                project=b["project"],
                rule=b["rule"],
                verdict=verdict,
                passed=comparable and b["passed"],
            )
        )
    return results


def projects(jobs):
    grouped = {}
    for j in jobs:
        if j["kind"] == "benchmark":
            continue
        repo = j["repo"]
        if repo not in grouped:
            grouped[repo] = dict(
                name=j["project"],
                repo=repo,
                rules=f.project_rules(repo),
                versions=f.read(f.rules_path(repo)).get("history", [])
                if f.rules_path(repo).exists()
                else [],
                deployment=deploy.info(repo),
                count=0,
                knowledge=[],
                candidate=None,
                eligible=[],
            )
        project = grouped[repo]
        project["count"] += 1
        if (
            project["deployment"]["current"]
            and project["deployment"]["current"]["job"] == j["id"]
            and j.get("hold")
        ):
            project["hold"] = j["hold"]
        if j["status"] == "applied" and j["passed"]:
            d = f.job(j["id"])
            try:
                _, _, plan, token = f.load(d)
                if token == f.read(latest(d) / "passed.json")["approval"]:
                    project["knowledge"].append(
                        dict(
                            id=d.name,
                            spec=plan["spec"],
                            features=[c["name"] for c in plan["cases"]],
                            source=plan.get("preserve", {}).get("source", ""),
                        )
                    )
            except (ValueError, OSError, KeyError):
                pass
        current = project["deployment"]["current"]
        if (
            j["kind"] == "job"
            and j["passed"]
            and not j.get("stack")
            and j["status"] in ("passed", "pr_failed", "applied")
        ):
            project["eligible"].append(j["id"])
            if not project["candidate"] and (not current or current["job"] == j["id"]):
                project["candidate"] = j["id"]
    return sorted(grouped.values(), key=lambda p: not p["deployment"]["current"])


def measurements(jobs):
    versions = {}
    for job in jobs:
        if not job.get("factoryVersion") or job["kind"] != "job":
            continue
        stats = versions.setdefault(
            job["factoryVersion"],
            dict(total=0, answered=0, blocked=0, approved=0, passed=0, tokens=0),
        )
        stats["total"] += 1
        stats["answered"] += job["status"] == "answered"
        stats["blocked"] += job.get("verdict") == "revise"
        stats["approved"] += job.get("verdict") == "pass"
        stats["passed"] += job["passed"]
        stats["tokens"] += sum(u.get("total") or 0 for u in job["usage"])
    return versions


def snapshot():
    with lock:
        jobs = []
        for p in sorted(f.RUNS.glob("*/project.json"), reverse=True):
            try:
                jobs.append(summary(p.parent))
            except (ValueError, OSError, KeyError):
                continue
        older = {i for j in jobs for i in j["priorIds"]}
        jobs = [j for j in jobs if j["id"] not in older]
        jobs.sort(
            key=lambda j: (j["id"][0].isdigit(), j.get("updated", j["id"])),
            reverse=True,
        )
        try:
            workflow = control.profile(f.RUNS)
        except Exception as exc:
            workflow = dict(error=str(exc)[:300])
        return dict(
            releases=promotion.ledger(f.RUNS),
            workflow=workflow,
            documents=control.documents(f.RUNS),
            jobs=jobs,
            comparisons=comparisons(jobs),
            projects=projects(jobs),
            definition=workflow,
            measurements=measurements(jobs),
            settings=prefs,
            github=delivery.login,
            suggestions=suggestions(),
            workers=2,
        )


class PendingDelivery(ValueError):
    def __init__(self, job):
        self.job = job
        super().__init__(
            f"上次交付（{job}）已应用，尚未提交。已核对全部改动与原补丁一致。"
        )


def pending_delivery(repo):
    # Only offer a checkpoint for a verified, unchanged delivery.
    if f.git(repo, "status", "--porcelain", "--untracked-files=all") == "":
        return None
    if f.git(repo, "diff", "--cached", "--name-only") or f.git(
        repo, "ls-files", "--others", "--exclude-standard"
    ):
        return None
    base = f.git(repo, "rev-parse", "HEAD")
    current = subprocess.check_output(
        ["git", "-C", str(repo), "diff", "--binary", base]
    )
    for job, state in list(states.items()):
        if state.get("status") != "applied":
            continue
        d = f.job(job)
        meta = f.read(d / "project.json")
        if Path(meta["repo"]) != repo or meta["base"] != base:
            continue
        run = latest(d)
        passed = f.read(run / "passed.json")
        if (
            passed["approval"] == f.load(d)[3]
            and hashlib.sha256(current).hexdigest() == passed["sha256"]
            and current == (run / "change.patch").read_bytes()
        ):
            return job
    return None


def prepare_repo(repo, confirmation):
    if Path(f.git(repo, "rev-parse", "--show-toplevel")) != repo:
        raise ValueError("请选择 Git 仓库根目录")
    job = pending_delivery(repo)
    if confirmation and confirmation != job:
        raise ValueError("仓库状态已变化，未提交任何文件。请重新检查。")
    if not job:
        return
    if not confirmation:
        raise PendingDelivery(job)
    f.git(
        repo,
        "-c",
        "user.name=Web Factory",
        "-c",
        "user.email=factory@localhost",
        "commit",
        "-a",
        "-m",
        "Apply Web Factory delivery " + job,
    )
    change(
        f.job(job),
        "applied",
        "已保存本地提交 " + f.git(repo, "rev-parse", "--short", "HEAD"),
    )


def action(body):
    op = body["op"]
    if op in ("propose", "dispatch", "syncRelease", "reject"):
        with promotion.lock:
            promotion.request(
                f.RUNS, body, snapshot()["projects"] if op == "propose" else []
            )
            return ""
    with lock:
        if op == "workflow":
            control.configure(f.RUNS, body)
            return ""
        if op == "document":
            control.document(f.RUNS, body, f.stamp)
            return ""
        if op == "convert":
            return control.convert(f.RUNS, body, f, register, enqueue)
        if op == "saveProject":
            repo = body["repo"]
            if not any(p["repo"] == repo for p in snapshot()["projects"]):
                raise ValueError("未找到该项目")
            if body["expected"] != f.project_rules(repo):
                raise ValueError("项目约定已更新，请刷新后再编辑")
            rules = body["rules"].strip()
            if len(rules) > 4000:
                raise ValueError("约定最多 4000 字")
            path = f.rules_path(repo)
            path.parent.mkdir(exist_ok=True)
            history = f.read(path).get("history", []) if path.exists() else []
            if rules != body["expected"]:
                history.append(dict(at=f.assurance.stamp(), rules=body["expected"]))
                store(path, dict(rules=rules, history=history))
            return ""
        if op == "create":
            task = body["task"].strip()
            if not task:
                raise ValueError("请填写需求")
            if body["type"] == "new":
                name = body["repo"].strip()
                if not re.fullmatch(r"[\w-]{1,64}", name):
                    raise ValueError("新项目名仅限汉字、字母、数字、下划线和短横线")
                repo = f.HOME.parent / name
                f.init(repo)
            else:
                repo = Path(body["repo"].strip()).expanduser().resolve()
                prepare_repo(repo, body.get("checkpoint"))
            cfg = f.read(
                f.HOME
                / {
                    "new": "factory.json",
                    "static": "factory.json",
                    "vite": "vite.json",
                    "stack": "fullstack.json",
                }[body["type"]]
            )
            return create(f.manifest(repo, cfg), task)
        if op == "settings":
            rates = body["rates"]
            for name, values in rates.items():
                if (
                    (name != "Codex 默认" and not ident(name))
                    or len(values) != 3
                    or not all(
                        type(n) in (int, float) and math.isfinite(n) and n >= 0
                        for n in values
                    )
                ):
                    raise ValueError("单价格式错误")
            prefs.update(rates=rates, default=ident(body["model"]))
            store(settings_path, prefs)
            return ""
        if op == "login":
            delivery.connect()
            return ""
        if op == "rule":
            rule = body["rule"].strip()[:1200]
            prefs["rules"].append(dict(rule=rule, at=f.stamp()))
            prefs["active"] = rule
            store(settings_path, prefs)
            return ""
        d = f.job(body["id"])
        s = states.get(d.name, {})
        if any(
            parent_ticket(path.parent) == d
            for path in f.RUNS.glob("*/project.json")
            if path.parent.name > d.name
        ):
            raise ValueError("这是历史版本，请在当前工单操作")
        if op == "stop":
            if body.get("generation") != s.get("generation"):
                raise ValueError("任务已变化")
            if s.get("status") == "queued":
                change(d, "interrupted", "排队已取消")
            elif (
                s.get("status") == "running"
                and s.get("action") in ("plan", "build")
                and not s.get("delivering")
            ):
                change(d, "running", "请求停止，当前步骤完成后生效", stopping=True)
            else:
                raise ValueError("该任务无法停止")
            return ""
        if s.get("status") in ("running", "queued"):
            raise ValueError("任务执行中")
        if op == "attest":
            if s.get("status") != "evidence" or s.get("kind") != "job":
                raise ValueError("当前工单不接受签署")
            remaining = f.assurance.attest(d, latest(d), body)
            change(
                d,
                "evidence" if remaining else "passed",
                "人工验收记录 · " + body["cap"],
            )
            if not remaining and s.get("publish"):
                enqueue(d, "pr")
            return d.name
        if op == "retry":
            if s.get("status") not in ("failed", "interrupted", "pr_failed"):
                raise ValueError("不能重试")
            enqueue(d, "pr" if s["status"] == "pr_failed" else s["action"])
            return d.name
        if op == "revise":
            current = summary(d)
            if (
                current["status"]
                not in ("review", "clarify", "answered", "evidence", "failed")
                or current["kind"] == "benchmark"
            ):
                raise ValueError("当前状态不支持修改规格")
            if body.get("version", current["version"]) != current["version"]:
                raise ValueError("需求版本已更新，请刷新")
            meta = f.read(d / "project.json")
            task = (d / "task.txt").read_text()
            if (d / "plan.json").exists():
                task += "\n原规格：" + f.read(d / "plan.json")["spec"]
            questions = (
                f.read(d / "plan.json").get("questions", [])
                if (d / "plan.json").exists()
                else []
            )
            if s.get("status") == "clarify":
                questions = f.read(d / "routing.json")["triage"]["questions"]
            if questions:
                answers = body.get("answers", [])
                if len(answers) != len(questions) or any(
                    not a.strip() for a in answers
                ):
                    raise ValueError("请回答所有待确认问题")
                task += "\n本轮已确认答复（优先于暂定方案）：" + json.dumps(
                    list(zip(questions, answers)), ensure_ascii=False
                )
            if body.get("stack"):
                meta["config"] = f.read(f.HOME / "fullstack.json")
                task += "\n已批准采用全栈技术模板，保留业务范围，不得退回静态原型。"
            return revise(
                d,
                f.manifest(Path(meta["repo"]), meta["config"]),
                task + "\n修改意见优先：" + body["text"],
            )
        if op == "bench":
            return benchmark(d, body["models"], body.get("candidate", ""))[0]
        if op in ("deploy", "revertRelease"):
            if s.get("kind") != "job" or summary(d)["status"] not in (
                "passed",
                "pr_failed",
                "applied",
            ):
                raise ValueError("仅支持已通过验收的正式工单")
            version = body["version"] if op == "revertRelease" else ""
            if op == "revertRelease" and not version:
                raise ValueError("请选择历史版本")
            deploy.request(d, latest(d), version, body["expected"])
            return d.name
        if op == "apply":
            if s.get("kind") != "job" or s["status"] not in ("passed", "pr_failed"):
                raise ValueError("未通过验收")
            f.apply_patch(d, latest(d))
            change(d, "applied", "已应用，尚未提交")
            return d.name
        if op == "approve":
            if summary(d)["status"] != "review":
                raise ValueError("工单不在待确认状态")
            meta, task, plan, token = f.load(d)
            f.ofs.check_gate(plan)
            f.assurance.check_scope(meta, task, plan)
            if body.get("autoDeploy") and meta["config"].get("stack"):
                raise ValueError("全栈应用不能自动发布到静态地址")
            if plan.get("projectRules", "") != f.project_rules(meta["repo"]):
                raise ValueError("项目约定已更新，请按新约定重新生成规格")
            if token != body["token"]:
                raise ValueError("规格已更新")
            if meta["config"] not in [
                f.read(f.HOME / n)
                for n in ("factory.json", "vite.json", "fullstack.json")
            ]:
                raise ValueError("自定义命令需离线审核")
            slug = body.get("publish", "")
            if slug and (
                not delivery.login["connected"]
                or slug != delivery.remote(Path(meta["repo"]))
            ):
                raise ValueError("请检查 GitHub 登录和 origin")
            if not s:
                register(d)
            states[d.name].update(
                token=token, publish=slug, autoDeploy=body.get("autoDeploy") is True
            )
            enqueue(d, "build")
            return d.name
        raise ValueError("未知操作")
