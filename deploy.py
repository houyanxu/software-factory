"""Versioned loopback releases for approved web jobs."""

import hashlib
import http.client
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import factory as f

pool = ThreadPoolExecutor(2)
lock = threading.RLock()

PUBLIC = set(
    ".html .css .js .mjs .json .webmanifest .png .jpg .jpeg .webp .avif .ico .gif .svg .woff .woff2 .ttf .otf .mp4 .mp3 .webm .wav .wasm .xml .txt .csv".split()
)


def folder(repo):
    return f.RUNS / "deployments" / hashlib.sha256(repo.encode()).hexdigest()[:16]


def read(root):
    p = root / "state.json"
    return (
        f.read(p)
        if p.exists()
        else dict(current=None, history=[], busy=False, message="尚未部署")
    )


def save(root, state, **fields):
    state.update(fields)
    tmp = root / "state.tmp"
    f.save(tmp, state)
    tmp.replace(root / "state.json")


def info(repo):
    state = read(folder(repo))
    if state["current"]:
        state["url"] = f"http://127.0.0.1:{state['port']}/"
    return state


def port_for(root):
    used = {f.read(p)["port"] for p in root.parent.glob("*/state.json")}
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    if port in used:
        return port_for(root)
    return port


def start(root, port):
    if not shutil.which("launchctl"):
        raise ValueError("内置本机持久部署需要 macOS launchctl")
    label = "local.webfactory.site." + root.name
    if subprocess.run(["launchctl", "list", label], capture_output=True).returncode:
        subprocess.run(
            [
                "launchctl",
                "submit",
                "-l",
                label,
                "-e",
                str(root / "server.log"),
                "--",
                sys.executable,
                str(f.HOME / "news_server.py"),
                str(port),
                "--release",
                str(root),
            ],
            check=True,
        )
    for _ in range(40):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return
        except OSError:
            time.sleep(0.1)
    raise ValueError("部署服务未启动，请检查本机端口")


def probe(root, port, version):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        client.request("GET", "/")
        res = client.getresponse()
        if (
            res.status != 200
            or res.getheader("X-Release") != version
            or res.read() != (root / version / "index.html").read_bytes()
        ):
            raise ValueError("首页健康检查未通过，检查端口和服务版本")
    finally:
        client.close()


def digest(site):
    h = hashlib.sha256()
    for file in sorted(site.rglob("*")):
        if file.is_symlink():
            raise ValueError("发布目录不允许符号链接")
        if file.is_file():
            h.update(
                file.relative_to(site).as_posix().encode()
                + b"\0"
                + hashlib.sha256(file.read_bytes()).digest()
            )
    return h.hexdigest()


def export(source, site):
    site.mkdir()
    for file in source.rglob("*"):
        rel = file.relative_to(source)
        if any(x.startswith(".") or x == "node_modules" for x in rel.parts):
            continue
        if file.is_symlink():
            raise ValueError("不支持发布符号链接 " + str(rel))
        if (
            file.is_file()
            and file.suffix.lower() in PUBLIC
            and file.name not in ("package.json", "package-lock.json")
        ):
            (site / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, site / rel)
    if not (site / "index.html").is_file():
        raise ValueError("发布目录缺少 index.html")


def build(d, run, root, version, progress):
    f.assurance.require(d, run, local=True)
    meta, _, plan, token = f.load(d)
    passed = f.read(run / "passed.json")
    patch = (run / "change.patch").read_bytes()
    if (
        passed["approval"] != token
        or passed["sha256"] != hashlib.sha256(patch).hexdigest()
    ):
        raise ValueError("规格或补丁已变化，请重新验收")
    cfg = meta["config"]
    if cfg not in [f.read(f.HOME / n) for n in ("factory.json", "vite.json")]:
        raise ValueError("仅支持静态和 Vite 模板")
    out = root / ("checks-" + version)
    out.mkdir()
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp) / "work"
        subprocess.run(
            ["git", "clone", "-qn", "--no-local", meta["repo"], str(work)],
            check=True,
            timeout=120,
        )
        f.git(work, "checkout", "--detach", "-q", meta["base"])
        subprocess.run(
            ["git", "apply", "--index", "-"], cwd=work, input=patch, check=True
        )
        progress("安装依赖并构建发布文件")
        f.commands(work, cfg["setup"], out / "setup.log")
        f.commands(work, cfg["checks"], out / "build.log")
        site = Path(tmp) / "site"
        export(work / "dist" if cfg["setup"] else work, site)
        progress("在发布文件上复验桌面和手机场景")
        failures = f.verify(
            site, f.read(f.HOME / "factory.json"), out, plan, source=work
        )
        if failures:
            raise ValueError("发布复验失败 " + str(failures[0])[:350])
        checksum = digest(site)
        site.rename(root / version)
        return dict(
            version=version,
            job=d.name,
            base=meta["base"][:8],
            sha=checksum,
            run=run.name,
            evidence=f.assurance.identity(run),
        )


def execute(root, state, d, run, target):
    old = state["current"]

    def progress(message):
        save(root, state, message=message)

    try:
        release = target or build(d, run, root, f.stamp(), progress)
        version = release["version"]
        if digest(root / version) != release["sha"]:
            raise ValueError("版本文件已改变，无法回滚")
        progress("启动本机服务")
        start(root, state["port"])
        save(root, state, current=release, message="切换版本并检查首页")
        probe(root, state["port"], version)
        entry = dict(
            release,
            at=datetime.now().strftime("%m-%d %H:%M:%S"),
            action=state["action"],
        )
        save(
            root,
            state,
            busy=False,
            history=[entry, *state["history"]],
            message="首页健康检查通过",
            error="",
        )
    except Exception as exc:
        save(
            root,
            state,
            current=old,
            busy=False,
            message=state["action"] + "失败",
            error=str(exc)[:600],
        )


def request(d, run, rollback="", expected=None, auto=False):
    root = folder(f.read(d / "project.json")["repo"])
    with lock:
        root.mkdir(exist_ok=True, parents=True)
        state = read(root)
        if state["busy"]:
            raise ValueError("该项目正在部署")
        current = state["current"] or {}
        if expected is not None and expected != current.get("version", ""):
            raise ValueError("当前版本已更新，请刷新确认")
        if auto and current.get("job", "") > d.name:
            raise ValueError("已有较新工单上线，跳过自动部署")
        target = None
        action = "重新部署" if current.get("job") == d.name else "部署"
        if rollback:
            target = next(
                (x for x in state["history"] if x["version"] == rollback), None
            )
            if not target or rollback == current.get("version"):
                raise ValueError("请选择本项目历史版本")
            if "run" not in target or not target.get("evidence"):
                raise ValueError("历史版本缺少绑定证据，请重新验收")
            source = f.job(target["job"])
            jobrun = source / target["run"]
            if jobrun.resolve().parent != source or target[
                "evidence"
            ] != f.assurance.identity(jobrun):
                raise ValueError("回滚版本证据不匹配")
            f.assurance.require(source, jobrun, local=True)
            action = "回滚"
        if "port" not in state:
            state["port"] = port_for(root)
        save(
            root,
            state,
            previous=state["current"],
            busy=True,
            action=action,
            message="校验版本" if target else "校验工单并还原 Git 基线",
            error="",
        )
        return pool.submit(execute, root, state, d, run, target)


def restore():
    for p in f.RUNS.glob("deployments/*/state.json"):
        state = f.read(p)
        if state["busy"]:
            save(
                p.parent,
                state,
                busy=False,
                current=state["previous"],
                message="部署中断",
                error="已恢复部署前的版本",
            )
        if state["current"]:
            pool.submit(start, p.parent, state["port"])
