"""One private Docker network, a clean database and a temporary web service per run."""

import base64
from contextlib import contextmanager
from pathlib import Path
import json
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import urllib.request
import uuid
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Docker internal networks cannot expose host ports. Relay HTTP through exec
# without connecting the candidate to any routable network.
RELAY = """
import sys,http.client,json,base64
method,path,headers,data=json.load(sys.stdin)
c=http.client.HTTPConnection("127.0.0.1",8000,timeout=12)
c.request(method,path,body=base64.b64decode(data),headers=headers)
r=c.getresponse()
print(json.dumps([r.status,r.getheaders(),base64.b64encode(r.read(8000000)).decode()]))
"""


def bridge(app):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 <= size <= 1000000 or not self.path.startswith("/"):
                    return self.send_error(400)
                data = [
                    self.command,
                    self.path,
                    dict(self.headers),
                    base64.b64encode(self.rfile.read(size)).decode(),
                ]
                status, headers, body = json.loads(
                    subprocess.check_output(
                        [DOCKER, "exec", "-i", app, "python", "-c", RELAY],
                        input=json.dumps(data).encode(),
                        stderr=subprocess.DEVNULL,
                        timeout=16,
                    )
                )
                self.send_response(status)
                for k, v in headers:
                    if k.lower() in (
                        "content-type",
                        "content-encoding",
                        "cache-control",
                        "content-security-policy",
                        "location",
                    ):
                        self.send_header(k, v)
                self.end_headers()
                self.wfile.write(base64.b64decode(body))
            except Exception:
                self.send_error(502)

        do_POST = do_GET

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


DOCKER = shutil.which("docker") or str(Path.home() / ".orbstack/bin/docker")


@contextmanager
def server(work, config, folder):
    name = "wf-" + uuid.uuid4().hex[:12]
    app = name + "-web"
    db = name + "-db"
    image = name + ":test"
    with (folder / "server.log").open("w") as log:

        def run(*args, timeout=180, strict=True):
            sub = subprocess.run(
                [DOCKER, *args],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=timeout,
            )
            log.write(sub.stdout.replace(password, "***"))
            log.flush()
            if strict and sub.returncode:
                raise ValueError("隔离环境失败，请检查 server.log · " + args[0])
            return sub.stdout

        srv = None
        password = secrets.token_hex(18)
        opts = [
            "--network",
            name,
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--memory=768m",
            "--cpus=1",
            "--pids-limit=160",
            "--read-only",
            "--tmpfs",
            "/tmp",
            "-e",
            "COLLECT=0",
            "-e",
            "DATABASE_URL=postgresql://postgres:"
            + password
            + "@"
            + db
            + "/factory_test",
        ]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                # Build only tracked candidate files. No .git, env files or host credentials.
                paths = (
                    subprocess.check_output(["git", "ls-files", "-z"], cwd=work)
                    .decode()
                    .split("\0")
                )
                for rel in filter(None, paths):
                    file = work / rel
                    if (
                        file.is_symlink()
                        or file.name.startswith(".env")
                        or not file.is_file()
                    ):
                        continue
                    dest = Path(tmp) / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(file, dest)
                run("build", "-t", image, tmp, timeout=480)
            run("network", "create", "--internal", name)
            run(
                "run",
                "-d",
                "--name",
                db,
                "--network",
                name,
                "--tmpfs",
                "/var/lib/postgresql/data",
                "-e",
                "POSTGRES_PASSWORD=" + password,
                "-e",
                "POSTGRES_DB=factory_test",
                "postgres:16-alpine",
            )
            for _ in range(45):
                if "accepting connections" in run(
                    "exec",
                    db,
                    "pg_isready",
                    "-h",
                    "127.0.0.1",
                    "-U",
                    "postgres",
                    strict=False,
                ):
                    break
                time.sleep(0.5)
            else:
                raise ValueError("隔离数据库未就绪")
            result = run(
                "run",
                "--rm",
                "--name",
                name + "-test",
                *opts,
                image,
                "python",
                "-m",
                "unittest",
                "test_service",
            )
            count = re.search(r"Ran (\d+) tests?", result)
            if not count or "skipped=" in result or int(count[1]) < 1:
                raise ValueError("全栈验证无有效测试")
            if (work / "seed_test.py").is_file():
                run("run", "--rm", *opts, image, "python", "seed_test.py")
            run("run", "-d", "--name", app, *opts, image)
            srv = bridge(app)
            base = f"http://127.0.0.1:{srv.server_port}"

            def ready():
                for _ in range(35):
                    try:
                        with urllib.request.urlopen(base + "/health", timeout=2) as res:
                            if json.load(res).get("ok"):
                                return
                    except (OSError, ValueError):
                        pass
                    time.sleep(0.35)
                run("logs", app, strict=False)
                raise ValueError("容器健康检查失败")

            ready()
            run("restart", app)
            ready()
            (folder / "stack.json").write_text(
                json.dumps(dict(ready=True, restart=True, tests=int(count[1])))
            )
            yield base
        finally:
            if srv:
                srv.shutdown()
                srv.server_close()
            run("rm", "-f", app, name + "-test", db, strict=False)
            run("network", "rm", name, strict=False)
            run("image", "rm", image, strict=False)
