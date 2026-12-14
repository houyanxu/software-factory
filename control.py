"""Persist the operator's edits separately from the immutable OFS source and job snapshots."""

import difflib
import json
import re
from pathlib import Path
import assurance
import ofs


def read(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def save(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2))
    tmp.replace(path)


def active(root):
    base = ofs.compile_factory()
    history = read(root / "workflow.json", [])
    if history:
        cfg = history[-1]["settings"]
        if cfg.get("source") != ofs.fingerprint(base):
            raise ValueError("OFS 源文件已更新，请核对并重新保存角色配置")
        if not cfg.get("reset"):
            apply(base, cfg)
    return base


def apply(snapshot, cfg):
    stages = snapshot["factory"]["blueprint"]["stages"]
    for name, props in cfg["agents"].items():
        if name not in snapshot["workers"] or name == "qa":
            raise ValueError("执行器不可更改")
        model = props["model"].strip()
        if not re.fullmatch(r"[\w][\w./:-]{0,89}|", model):
            raise ValueError("模型名不正确")
        snapshot["workers"][name].update(model=model, body=field(props, "body", 3000))
    for name, prompt in cfg["prompts"].items():
        if name not in stages or name == "verify":
            raise ValueError("验收逻辑不可编辑")
        stages[name]["prompt"] = field({"prompt": prompt}, "prompt", 3000)
    if (
        type(cfg["investigate"]) is not bool
        or type(cfg["rounds"]) is not int
        or not 1 <= cfg["rounds"] <= 4
    ):
        raise ValueError("流程参数错误")
    if not cfg["investigate"]:
        stages.pop("investigate", None)
        for edge in stages["triage"]["to"]:
            if edge["when"] == "bug":
                edge["stage"] = "spec"
    elif "investigate" not in stages:
        raise ValueError("基础定义不含故障调查阶段")
    snapshot["rounds"] = cfg["rounds"]


def field(data, key, n, required=True):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > n or required and not value.strip():
        raise ValueError("请检查必填字段和长度 · " + key)
    return value.strip()


def profile(root):
    path = root / "workflow.json"
    hist = read(path, [])
    base = ofs.compile_factory()
    source = ofs.fingerprint(base)
    stale = bool(hist and hist[-1]["settings"]["source"] != source)
    original = base["factory"]["blueprint"]["stages"]
    current = base if stale else active(root)
    stages = current["factory"]["blueprint"]["stages"]
    return dict(
        defaults=original,
        source=source,
        rev=len(hist),
        stale=stale,
        version=ofs.fingerprint(current),
        workers=current["workers"],
        rounds=current.get("rounds"),
        stages=[dict(name=k, **v) for k, v in stages.items()],
        history=[
            dict(reason=h["reason"], at=h["at"], version=h["version"]) for h in hist
        ],
    )


def configure(root, b):
    path = root / "workflow.json"
    history = read(path, [])
    base = ofs.compile_factory()
    source = ofs.fingerprint(base)
    if b["rev"] != len(history) or b["source"] != source:
        raise ValueError("流程已修改，请刷新")
    if b.get("reset") is True:
        cfg = dict(source=source, reset=True)
    elif "restore" in b:
        i = b["restore"]
        if type(i) is not int or not 0 <= i < len(history):
            raise ValueError("版本不存在")
        cfg = history[i]["settings"]
        if cfg["source"] != source:
            raise ValueError("基础定义不一致")
    else:
        cfg = dict(
            source=source,
            agents=b["agents"],
            prompts=b["prompts"],
            investigate=b["investigate"],
            rounds=b["rounds"],
        )
        if set(cfg["agents"]) != set(base["workers"]) - {"qa"} or set(
            cfg["prompts"]
        ) != set(base["factory"]["blueprint"]["stages"]) - {"verify"}:
            raise ValueError("角色或阶段不完整")
    if not cfg.get("reset"):
        apply(base, cfg)
    history.append(
        dict(
            at=assurance.stamp(),
            reason=field(b, "reason", 180),
            settings=cfg,
            version=ofs.fingerprint(base),
        )
    )
    save(path, history)


def documents(root):
    docs = read(root / "requirements.json", {})
    result = []
    for key, versions in reversed(list(docs.items())):
        row = versions[-1]
        diff = []
        if len(versions) > 1:
            for k in [
                "title",
                "goal",
                "scope",
                "acceptance",
                "priority",
                "owner",
                "type",
                "repo",
            ]:
                if versions[-2][k] != row[k]:
                    diff.extend(
                        difflib.unified_diff(
                            versions[-2][k].splitlines(),
                            row[k].splitlines(),
                            fromfile=k,
                            tofile=k,
                            lineterm="",
                        )
                    )
        result.append(
            dict(**row, id=key, rev=len(versions), diff=diff, versions=versions)
        )
    return result


def document(root, b, stamp):
    path = root / "requirements.json"
    docs = read(path, {})
    key = b.get("doc") or stamp()
    history = docs.setdefault(key, [])
    if b["rev"] != len(history) or (not history and b.get("doc")):
        raise ValueError("需求版本已变化")
    if history and history[-1].get("ticket"):
        raise ValueError("已转为工单，请在原工单继续修改")
    data = {
        k: field(b, k, n)
        for k, n in dict(
            title=100,
            goal=2500,
            scope=2500,
            acceptance=3500,
            owner=80,
            priority=2,
            type=10,
            repo=1024,
        ).items()
    }
    if (
        data["priority"] not in ["P0", "P1", "P2"]
        or data["type"] not in ["static", "vite", "stack"]
        or not Path(data["repo"]).is_absolute()
    ):
        raise ValueError("请填写项目绝对路径并选择模板、优先级")
    history.append(dict(**data, at=assurance.stamp()))
    save(path, docs)


def convert(root, b, f, register, enqueue):
    path = root / "requirements.json"
    docs = read(path, {})
    versions = docs[b["doc"]]
    if b["rev"] != len(versions):
        raise ValueError("需求已变更")
    row = versions[-1]
    if row.get("ticket"):
        return row["ticket"]
    cfg = f.read(
        f.HOME
        / (
            {"static": "factory", "stack": "fullstack", "vite": "vite"}[row["type"]]
            + ".json"
        )
    )
    meta = f.manifest(Path(row["repo"]), cfg)
    task = "\n".join(
        [
            row["title"],
            row["priority"] + " · " + row["owner"],
            "目标",
            row["goal"],
            "范围与非目标",
            row["scope"],
            "必须满足的验收条件",
            row["acceptance"],
        ]
    )
    d = root / f.stamp()
    d.mkdir()
    f.save(d / "project.json", meta)
    (d / "task.txt").write_text(task)
    register(d, requirement=b["doc"], requirementVersion=b["rev"])
    row["ticket"] = d.name
    save(path, docs)
    enqueue(d, "plan")
    return d.name


def trace(d, run):
    """Show only reviewable artifacts, never raw command logs or environment data."""
    routing = read(d / "routing.json", {})
    plan = read(d / "plan.json", {})
    flow = plan.get("workflow", routing)
    rows = []

    def append(role, description, value):
        if value:
            rows.append(dict(role=role, name=description, content=str(value)[:10000]))

    append("客户", "需求输入", (d / "task.txt").read_text())
    append("foreman", "分流依据", flow.get("triage", {}).get("summary"))
    append("analyst", "故障调查", flow.get("investigation"))
    append("product", "规格", plan.get("spec"))
    append("reviewer", "独立评审", flow.get("review", {}).get("summary"))
    if run.exists():
        for folder in sorted(run.iterdir()):
            if not folder.name.isdigit() or not folder.is_dir():
                continue
            label = "第 " + folder.name + " 轮 · "
            summary = folder / "summary.md"
            if summary.is_file():
                append(
                    "developer", label + "交付说明", summary.read_text(errors="replace")
                )
            append(
                "reviewer",
                label + "实施评审",
                read(folder / "code-review.json", {}).get("summary"),
            )
            checks = read(folder / "results.json", [])
            if checks:
                append(
                    "qa",
                    label + "浏览器验收",
                    "\n".join(
                        f"{r['width']} · {r['name']} · {r['errors'] or '通过'}"
                        for r in checks
                    ),
                )
    return rows
