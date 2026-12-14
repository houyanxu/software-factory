import json
import re
import time
from contextvars import ContextVar

model = ContextVar("model", default="")
rule = ContextVar("rule", default="")
notify = ContextVar("notify", default=lambda x: None)


def collect(log, role, started, ok):
    text = log.read_text(errors="replace")
    uses = []
    for line in text.splitlines():
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "turn.completed" and event.get("usage"):
            uses.append(event["usage"])
    selected = model.get()
    match = re.search(r"^model: (.+)$", text, re.M)
    data = dict(
        role=role,
        model=selected or (match[1] if match else "Codex 默认"),
        seconds=round(time.monotonic() - started, 1),
        ok=ok,
    )
    if uses:
        for k in ["input_tokens", "cached_input_tokens", "output_tokens"]:
            data[k] = sum(u.get(k, 0) or 0 for u in uses)
        data["total"] = data["input_tokens"] + data["output_tokens"]
    else:
        m = re.search(r"tokens used\s*([\d,]+)", text)
        data["total"] = int(m[1].replace(",", "")) if m else None
    return data


def cost(data, rates):
    if "input_tokens" not in data:
        return None
    r = rates.get(data["model"])
    if not r:
        return None
    cached = data["cached_input_tokens"]
    return (
        (data["input_tokens"] - cached) * r[0]
        + cached * r[1]
        + data["output_tokens"] * r[2]
    ) / 1e6


profile = ContextVar("workflow", default={})
benchmark = ContextVar("benchmark", default=False)
cancel = ContextVar("cancel", default=lambda: False)


def check():
    if cancel.get()():
        raise InterruptedError("已按操作员请求停止")
