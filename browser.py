import json
import os
import signal
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

import continuity
import feed_checks

ARITY = dict(
    goto=1, fill=2, click=1, check=1, press=1, reload=0, visible=1, absent=1, value=2
)


def validate(plan, minimum=2):
    if (
        not isinstance(plan, dict)
        or not isinstance(plan.get("spec"), str)
        or not plan["spec"].strip()
    ):
        raise ValueError("缺少规格")
    cases = plan.get("cases")
    if not isinstance(cases, list) or not minimum <= len(cases) <= 10:
        raise ValueError(f"需要 {minimum} 到 10 个场景")
    for case in cases:
        steps = case["steps"]
        if not case["name"] or not isinstance(steps, list) or not 2 <= len(steps) <= 40:
            raise ValueError("场景为空或过长")
        for s in steps:
            if (
                not isinstance(s, list)
                or not s
                or not all(isinstance(v, str) for v in s)
                or ARITY.get(s[0], -2) != len(s) - 1
            ):
                raise ValueError(f"非法浏览器动作 {s}")
            if s[0] == "goto" and (
                not s[1].startswith("/") or s[1].startswith("//") or "\\" in s[1]
            ):
                raise ValueError("只接受站内路径")
        if (
            steps[0][0] != "goto"
            or not any(s[0] == "visible" for s in steps)
            or steps[-1][0] not in ("visible", "absent", "value")
        ):
            raise ValueError("场景须从 goto 开始，有正向断言，以断言结尾")


@contextmanager
def server(cwd, config, folder):
    if config.get("stack"):
        import stack_runner

        with stack_runner.server(cwd, config, folder) as base:
            yield base
        return
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    base = "http://127.0.0.1:" + port
    cmd = [s.replace("{port}", port) for s in config["serve"]]
    with (folder / "server.log").open("w") as log:
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=log,
            stderr=log,
            start_new_session=True,
            env={**os.environ, "PORT": port, "HOST": "127.0.0.1"},
        )
        try:
            for _ in range(150):
                if proc.poll() is not None:
                    raise ValueError("服务启动失败，查看 server.log")
                try:
                    with socket.create_connection(
                        ("127.0.0.1", int(port)), timeout=0.3
                    ):
                        break
                except OSError:
                    time.sleep(0.4)
            else:
                raise ValueError("服务启动超时")
            yield base
        finally:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            except ProcessLookupError:
                pass


def step(page, base, op, *args):
    a = args[0] if args else None
    if op == "goto":
        r = page.goto(base + a)
        if not r or r.status >= 400:
            raise ValueError("页面无法访问")
    elif op == "reload":
        page.reload()
    elif op == "fill":
        page.get_by_label(a, exact=True).fill(args[1])
    elif op == "check":
        # A checked item can disappear immediately in a filtered list.
        box = page.get_by_role("checkbox", name=a, exact=True)
        if not box.is_checked():
            box.click()
    elif op == "click":
        page.get_by_role("button", name=a, exact=True).or_(
            page.get_by_role("link", name=a, exact=True)
        ).click()
    elif op == "press":
        page.keyboard.press(a)
    elif op == "value":
        expect(page.get_by_label(a, exact=True)).to_have_value(args[1])
    elif op == "visible":
        expect(page.get_by_text(a, exact=True).first).to_be_visible()
    elif op == "absent":
        expect(page.get_by_text(a, exact=True).filter(visible=True)).to_have_count(0)
    else:
        raise ValueError(op)


def runtime(config, plan):
    contract = plan.get("preserve", {})
    if not config.get("stack") and contract.get("news") and contract.get("translated"):
        config = dict(
            config,
            serve=[
                sys.executable,
                str(Path(__file__).with_name("news_server.py")),
                "{port}",
            ],
        )
    return config


def test(cwd, config, folder, plan):
    validate(plan)
    contract = plan.get("preserve", {})
    plan = continuity.combined(plan)
    config = runtime(config, plan)
    results = []
    with server(cwd, config, folder) as base, sync_playwright() as pw:
        browser = pw.chromium.launch(channel=config.get("channel", "chrome"))
        for width in config["widths"]:
            for i, case in enumerate(plan["cases"], 1):
                ctx = browser.new_context(
                    viewport={"width": width, "height": 850}, service_workers="block"
                )
                ctx.route(
                    "**/*",
                    lambda r: r.continue_()
                    if r.request.url.startswith(base + "/")
                    else r.abort(),
                )
                if contract.get("news") and not config.get("stack"):
                    replay = json.loads(
                        (Path(__file__).parent / "fixtures/dev-feed.json").read_text()
                    )[:4]
                    ctx.route(
                        continuity.NEWS,
                        lambda route: route.fulfill(
                            json=replay, headers={"Access-Control-Allow-Origin": "*"}
                        ),
                    )
                page = ctx.new_page()
                page.set_default_timeout(5000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)[:400]))
                shot = f"{width}-{i}.png"
                try:
                    for s in case["steps"]:
                        step(page, base, *s)
                    if page.evaluate(
                        "document.documentElement.scrollWidth > innerWidth+2"
                    ):
                        errors.append("页面出现横向溢出")
                except Exception as e:
                    errors.append(f"{s} {str(e)[:450]}")
                finally:
                    try:
                        page.screenshot(
                            path=folder / shot, full_page=True, timeout=8000
                        )
                    except Exception as e:
                        errors.append(str(e)[:200])
                    ctx.close()
                results.append(
                    dict(name=case["name"], width=width, shot=shot, errors=errors)
                )
                print(width, case["name"], errors or "通过", flush=True)
            if contract.get("news") and not config.get("stack"):
                row = feed_checks.check(
                    browser,
                    base,
                    width,
                    folder,
                    len(plan["cases"]) + 1,
                    contract.get("translated"),
                )
                results.append(row)
                print(width, row["name"], row["errors"] or "通过", flush=True)
        browser.close()
    return results
