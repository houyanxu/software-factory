import hashlib
import os
import re
import subprocess
import tempfile
import threading
from pathlib import Path

import factory as f

login = {"connected": False, "message": "尚未登录", "busy": False}


def execute(args, cwd=None):
    p = subprocess.run(
        args,
        cwd=cwd,
        text=True,
        capture_output=True,
        timeout=100,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1"},
    )
    if p.returncode:
        raise ValueError(p.stderr[-480:] or "GitHub 操作失败")
    return p.stdout.strip()


def status():
    try:
        execute(["gh", "auth", "status", "--hostname", "github.com"])
        login.update(connected=True, message="已连接 github.com")
    except Exception:
        login.update(connected=False, message="尚未连接 GitHub")


def connect():
    if login["busy"]:
        return
    login.update(busy=True, message="正在请求设备码…")

    def run():
        try:
            with tempfile.TemporaryFile(mode="w+") as output:
                proc = subprocess.Popen(
                    [
                        "gh",
                        "auth",
                        "login",
                        "-h",
                        "github.com",
                        "--web",
                        "--git-protocol",
                        "https",
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=output,
                    env={**os.environ, "GH_BROWSER": "/usr/bin/true"},
                )
                for _ in range(300):
                    try:
                        proc.wait(timeout=2)
                        break
                    except subprocess.TimeoutExpired:
                        m = re.search(
                            rb"\b[A-Z0-9]{4}-[A-Z0-9]{4}\b",
                            os.pread(output.fileno(), 10000, 0),
                        )
                        if m:
                            login.update(
                                message="请在 GitHub 输入设备码 " + m[0].decode()
                            )
                else:
                    proc.terminate()
            status()
        except Exception as e:
            login.update(message=str(e))
        finally:
            login.update(busy=False)

    threading.Thread(target=run, daemon=True).start()


def remote(repo):
    try:
        url = subprocess.check_output(
            ["git", "-C", str(repo), "remote", "get-url", "origin"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except subprocess.CalledProcessError:
        return ""
    m = re.fullmatch(
        r"(?:https://github\.com/|git@github\.com:)([\w.-]+/[\w.-]+?)(?:\.git)?", url
    )
    return m[1] if m else ""


def publish(d, run, slug):
    f.assurance.require(d, run)
    meta, task, plan, token = f.load(d)
    repo = Path(meta["repo"])
    if not slug or remote(repo) != slug:
        raise ValueError("GitHub origin 已变化或不可用")
    passed = f.read(run / "passed.json")
    patch = (run / "change.patch").read_bytes()
    if (
        token != passed["approval"]
        or hashlib.sha256(patch).hexdigest() != passed["sha256"]
    ):
        raise ValueError("补丁已变化")
    base = execute(
        [
            "gh",
            "repo",
            "view",
            slug,
            "--json",
            "defaultBranchRef",
            "--jq",
            ".defaultBranchRef.name",
        ]
    )
    if (
        execute(["gh", "api", f"repos/{slug}/commits/{base}", "--jq", ".sha"])
        != meta["base"]
    ):
        raise ValueError("默认分支与本次基线不一致，请从最新默认分支重新生成")
    branch = "factory/" + d.name + "-" + run.name
    prior = execute(
        [
            "gh",
            "pr",
            "list",
            "-R",
            slug,
            "--head",
            branch,
            "--json",
            "url",
            "--jq",
            ".[0].url // empty",
        ]
    )
    if prior:
        return prior
    with tempfile.TemporaryDirectory() as tmp:
        execute(["git", "clone", "--no-local", "--quiet", str(repo), tmp])
        execute(["git", "checkout", "-b", branch, meta["base"]], tmp)
        subprocess.run(
            ["git", "apply", "--index", "-"], input=patch, cwd=tmp, check=True
        )
        execute(
            [
                "git",
                "-c",
                "user.name=Web Factory",
                "-c",
                "user.email=factory@localhost",
                "commit",
                "-m",
                "Web Factory " + d.name,
            ],
            tmp,
        )
        git = [
            "git",
            "-c",
            "credential.helper=",
            "-c",
            "credential.helper=!gh auth git-credential",
        ]
        url = "https://github.com/" + slug + ".git"
        existing = execute(git + ["ls-remote", url, "refs/heads/" + branch], tmp)
        if not existing:
            execute(git + ["push", url, "HEAD:refs/heads/" + branch], tmp)
        else:
            execute(git + ["fetch", url, branch], tmp)
            if execute(["git", "rev-parse", "FETCH_HEAD^{tree}"], tmp) != execute(
                ["git", "rev-parse", "HEAD^{tree}"], tmp
            ):
                raise ValueError("远端同名分支内容不同")
        return execute(
            [
                "gh",
                "pr",
                "create",
                "--draft",
                "--repo",
                slug,
                "--base",
                base,
                "--head",
                branch,
                "--title",
                "[Factory] " + task.splitlines()[0][:80],
                "--body",
                f"Web Factory {d.name} · 已通过 {len(plan['cases'])} 个场景，待人工审查。",
            ],
            tmp,
        )
