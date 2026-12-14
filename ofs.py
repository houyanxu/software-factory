"""Local, fail-closed OFS 0.1 profile. No configuration-supplied commands."""

import hashlib
import json
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

HOME = Path(__file__).resolve().parent
ROOT = HOME / "definition"
VENDOR = HOME / "vendor/ofs"


class UniqueKeys(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value):
            raise ValueError("OFS 定义中有重复字段")
        return result


def validate(name, data):
    common = json.loads((VENDOR / "common.schema.json").read_text())
    registry = Registry().with_resource(
        "common.schema.json", Resource.from_contents(common)
    )
    schema = json.loads((VENDOR / (name + ".schema.json")).read_text())
    error = next(
        Draft202012Validator(schema, registry=registry).iter_errors(data), None
    )
    if error:
        raise ValueError(f"OFS {name} {error.json_path} · {error.message[:240]}")


def fingerprint(snapshot):
    return hashlib.sha256(
        json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def edge(snapshot, stage, outcome=None):
    links = snapshot["factory"]["blueprint"]["stages"][stage]["to"]
    if isinstance(links, str):
        return links
    for entry in links:
        if entry["when"] == outcome:
            return entry["stage"]
    raise ValueError("未定义的流程分支 " + str(outcome))


def prompt(snapshot, stage):
    step = snapshot["factory"]["blueprint"]["stages"][stage]
    return snapshot["workers"][step["worker"]]["body"] + "\n" + step["prompt"]


def compile_factory(root=ROOT):
    if root.is_symlink() or any(
        p.is_symlink() for p in root.rglob("*") if ".git" not in p.parts
    ):
        raise ValueError("工厂定义不能包含符号链接")
    factory = yaml.load((root / "factory.yaml").read_text(), Loader=UniqueKeys)
    validate("factory", factory)
    workers = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).parts
        if rel[0] == ".git" or rel == ("factory.yaml",) or p.is_dir():
            continue
        if len(rel) != 3 or rel[0] != "workers" or rel[2] != "worker.md":
            raise ValueError("本机不支持的定义文件 " + str(p))
        text = p.read_text()
        if not text.startswith("---\n") or "\n---\n" not in text[4:]:
            raise ValueError("worker.md 缺少 YAML frontmatter")
        front, body = text[4:].split("\n---\n", 1)
        fields = yaml.load(front, Loader=UniqueKeys)
        validate("worker", fields)
        if set(fields) - {"workerRole", "description"} or not body.strip():
            raise ValueError("本机仅支持角色与提示词")
        workers[rel[1]] = dict(fields=fields, body=body.strip())
    flow = factory.get("blueprint")
    if not flow:
        raise ValueError("需要 blueprint")
    if (
        set(factory)
        - {
            "schemaVersion",
            "name",
            "repositories",
            "workerDefaults",
            "blueprint",
            "x-local",
        }
        or factory.get("x-local") != {"repository": "ticket"}
        or factory["repositories"]
        or factory["workerDefaults"] != {"harness": {"type": "codex", "model": ""}}
        or flow["start"] != {"to": "triage"}
        or flow["worker"] != "foreman"
        or [n for n, w in workers.items() if w["fields"].get("workerRole") == "foreman"]
        != ["foreman"]
    ):
        raise ValueError("请使用本机 Codex 配置、单一 foreman 和工单仓库")
    snapshot = dict(factory=factory, workers=workers)
    routes = {
        "triage": {"inquiry": "end", "clarify": "end", "change": "spec"},
        "spec": "review",
        "review": "implement",
        "implement": "verify",
        "verify": {"failed": "implement", "passed": "end"},
    }
    routes["triage"]["bug"] = "spec"
    if "investigate" in flow["stages"]:
        routes["investigate"] = "spec"
        routes["triage"]["bug"] = "investigate"
    if set(flow["stages"]) != set(routes):
        raise ValueError("流程缺失必要阶段或含不支持阶段")
    for name, definition in flow["stages"].items():
        if (
            definition["worker"] not in workers
            or not isinstance(definition.get("prompt"), str)
            or set(definition) - {"worker", "to", "prompt", "gates"}
            or (name == "triage") != (definition["worker"] == "foreman")
        ):
            raise ValueError("无法执行阶段 " + name)
        gates = definition.get("gates", {})
        if name == "review":
            if (
                list(gates) != ["approval"]
                or "when" in gates["approval"]
                or gates["approval"]["outputs"] != "approved"
            ):
                raise ValueError("必须人工确认当前版本")
        elif gates:
            raise ValueError("未知的审批环节")
        to = definition["to"]
        if isinstance(to, list):
            pairs = {item["when"]: item["stage"] for item in to}
            if len(to) != len(pairs):
                raise ValueError("重复分支")
            to = pairs
        if to != routes[name]:
            raise ValueError("本机不支持此跳转 " + name)
    if flow["stages"]["review"]["worker"] in [
        flow["stages"][x]["worker"] for x in ("spec", "implement")
    ]:
        raise ValueError("评审必须使用独立角色")
    return snapshot


if __name__ == "__main__":
    print(fingerprint(compile_factory()))


def validate_report(report, field, options, blocked):
    if (
        not isinstance(report, dict)
        or report.get(field) not in options
        or not isinstance(report.get("summary"), str)
        or not report["summary"].strip()
    ):
        raise ValueError("决策或依据缺失，已停止")
    questions = report.get("questions")
    if (
        not isinstance(questions, list)
        or len(questions) > 5
        or any(not isinstance(q, str) or not q.strip() for q in questions)
        or bool(questions) != (report[field] == blocked)
    ):
        raise ValueError("问题与决策不一致，已停止")


def check_gate(plan):
    if plan.get("questions"):
        raise ValueError("请先回答待确认问题并重新生成规格")
    if "workflow" in plan:
        flow = plan["workflow"]
        if (
            flow["review"]["verdict"] != "pass"
            or not flow["review"]["cases"]
            or flow["triage"]["route"] not in ("change", "bug")
        ):
            raise ValueError("独立评审尚未通过")
        snapshot = flow["definition"]
        if (
            flow["version"] != fingerprint(snapshot)
            or edge(snapshot, "review") != "implement"
        ):
            raise ValueError("流程快照无效")


def describe():
    try:
        snapshot = compile_factory()
        bp = snapshot["factory"]["blueprint"]
        return dict(
            version=fingerprint(snapshot),
            stages=[
                dict(name=k, worker=v["worker"], prompt=v["prompt"], to=v["to"])
                for k, v in bp["stages"].items()
            ],
        )
    except Exception as exc:
        return dict(error=str(exc)[:300])
