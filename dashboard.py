import json
import os
import re
import secrets
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import delivery
import engine as e
import factory as f
import prototype

secret = secrets.token_hex(24)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, data, kind="application/json; charset=utf-8", status=200):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(data)

    def host(self):
        return "127.0.0.1:" + str(self.server.server_port)

    def do_GET(self):
        if self.headers.get("Host") != self.host():
            return self.send({}, status=403)
        path = urllib.parse.urlsplit(self.path).path
        try:
            if path in ("/", "/app.js", "/style.css", "/studio.js", "/studio.css"):
                file = f.HOME / "panel" / (path[1:] or "index.html")
                data = file.read_bytes().replace(b"__CSRF__", secret.encode())
                return self.send(
                    data,
                    {
                        ".html": "text/html",
                        ".js": "text/javascript",
                        ".css": "text/css",
                    }[file.suffix]
                    + "; charset=utf-8",
                )
            match = re.fullmatch(
                r"/(prototype|download)/([\w-]+)(?:/([1-9][0-9]*))?\.html", path
            )
            if match:
                d = f.job(match[2])
                with e.lock:
                    if match[3]:
                        d = e.history(d)[int(match[3]) - 1]
                    _, _, plan, _ = f.load(d)
                    source = prototype.read(d, plan.get("prototype"))
                data = prototype.wrap(source).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header(
                    "Content-Security-Policy",
                    prototype.CSP + "; frame-src 'self'; frame-ancestors 'self'",
                )
                self.send_header("Referrer-Policy", "no-referrer")
                if match[1] == "download":
                    self.send_header(
                        "Content-Disposition",
                        f'attachment; filename="review-{prototype.digest(source)[:10]}.html"',
                    )
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/session":
                return self.send({"token": secret})
            if path == "/api/state":
                return self.send(e.snapshot())
            if re.fullmatch(r"/api/trace/[\w-]+", path):
                with e.lock:
                    d = f.job(path.split("/")[-1])
                    return self.send(e.control.trace(d, e.latest(d)))
            if path.startswith("/api/job/"):
                with e.lock:
                    return self.send(e.summary(f.job(path.split("/")[-1]), True))
            if re.fullmatch(
                r"/shots/[\w-]+/(?:[\w-]+/\d+|verify-[\d-]+)/\d+-\d+\.png", path
            ):
                img = (f.RUNS / path[7:]).resolve()
                if img.is_relative_to(f.RUNS):
                    return self.send(img.read_bytes(), "image/png")
        except Exception as exc:
            return self.send({"error": str(exc)}, status=400)
        self.send({}, status=404)

    def do_POST(self):
        if (
            len(sys.argv) > 1
            or self.path != "/api/action"
            or self.headers.get("Host") != self.host()
            or self.headers.get("Origin") != "http://" + self.host()
        ):
            return self.send(
                {"error": "页面来源无效或处于只读预览，请从本机控制台重新打开。"},
                status=403,
            )
        if self.headers.get("X-Factory") != secret:
            return self.send(
                {
                    "code": "stale_session",
                    "error": "控制台已重启，请复制需求并刷新页面。",
                },
                status=403,
            )
        try:
            n = int(self.headers["Content-Length"])
            if not 0 < n <= 64000:
                raise ValueError("请求过长")
            self.send({"id": e.action(json.loads(self.rfile.read(n)))})
        except e.PendingDelivery as exc:
            self.send(
                {"code": "pending_delivery", "job": exc.job, "error": str(exc)},
                status=409,
            )
        except Exception as exc:
            self.send({"error": str(exc)}, status=400)


if __name__ == "__main__":
    os.umask(0o077)
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    e.restore(readonly=len(sys.argv) > 1)
    threading.Thread(target=delivery.status, daemon=True).start()
    print(f"http://127.0.0.1:{port}", flush=True)
    server.serve_forever()
