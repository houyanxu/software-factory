"""Loopback-only news viewer and offline translation service."""

import html
import json
import mimetypes
import re
import sqlite3
import sys
import threading
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent
STORE = ROOT / "runs/translate"
sys.path.insert(0, str(STORE / "libs313"))
gate = threading.Lock()


@lru_cache(maxsize=1)
def model():
    import ctranslate2
    import sentencepiece

    folder = STORE / "translate-en_zh-1_9"
    return ctranslate2.Translator(
        str(folder / "model"), intra_threads=4, compute_type="int8"
    ), sentencepiece.SentencePieceProcessor(
        model_file=str(folder / "sentencepiece.model")
    )


def clean(text):
    return " ".join(html.unescape(re.sub("<[^>]*>", " ", text)).split())[:380]


def polish(result):
    terms = {
        "测试套房": "测试套件",
        "单位测试": "单元测试",
        "AI特工": "AI 智能体",
        "AI代理": "AI 智能体",
        "AI经纪人": "AI 智能体",
        "经纪人": "智能体",
        "克劳德": "Claude",
        "提示器": "提示词",
        "人工智能代理": "AI 智能体",
        "编码代理": "编程智能体",
        "大型语言模式": "大语言模型",
        "拉动请求": "拉取请求",
        "守卫栏": "安全护栏",
        "用户界面界面": "用户界面",
    }
    result = result.replace("▁", " ").strip()
    result = re.sub(r"[(（]原始内容存档于[^)）]*[)）]\.?", "", result)
    result = re.sub(r"([一-鿿])\1{3,}", r"\1", result)
    result = re.sub(r"(?<=[一-鿿]) +(?=[一-鿿])", "", result)
    result = re.sub(r"(?<=[一-鿿]), *", "，", result)
    result = re.sub(r"(?<=[一-鿿])\.$", "。", result)
    for key, value in terms.items():
        result = result.replace(key, value)
    return result.strip()


def tech_title(s):
    # Keep product names intact in short comparison headlines.
    pair = re.fullmatch(
        r"([A-Za-z0-9_./+ -]{2,35}) vs\.? ([A-Za-z0-9_./+ -]{2,35})", s, re.I
    )
    if pair:
        return pair[1] + " 与 " + pair[2] + " 对比"
    return None


def translate(texts):
    if (
        not isinstance(texts, list)
        or len(texts) > 160
        or not all(isinstance(x, str) for x in texts)
    ):
        raise ValueError()
    texts = list(map(clean, texts))
    with gate, sqlite3.connect(STORE / "translations.db") as db:
        db.execute(
            "create table if not exists cache (key text primary key, result text)"
        )
        done = {"": ""}
        for s in set(texts):
            row = db.execute("select result from cache where key=?", (s,)).fetchone()
            if row:
                done[s] = row[0]
            elif (
                re.search("[一-鿿]", s) and len(re.findall("[一-鿿]", s)) > len(s) * 0.4
            ):
                done[s] = s
        missing = [s for s in dict.fromkeys(texts) if s not in done]
        if missing:
            tr, sp = model()
            batches = [sp.encode(s, out_type=str) for s in missing]
            outputs = tr.translate_batch(
                batches,
                beam_size=2,
                max_batch_size=12,
                max_decoding_length=135,
                repetition_penalty=1.1,
            )
            for s, out in zip(missing, outputs):
                result = sp.decode(out.hypotheses[0]).strip()
                result = re.sub(r"(?<=[一-鿿]) +(?=[一-鿿])", "", result)
                result = re.sub(r"\.\.\.$", "…", result)
                if result:
                    db.execute("insert or replace into cache values(?,?)", (s, result))
                done[s] = result
        return [tech_title(s) or polish(done[s]) for s in texts]


class Handler(BaseHTTPRequestHandler):
    def send(self, body, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if getattr(self.server, "release", None):
            root = self.server.release
            if self.headers.get("Host") != "127.0.0.1:" + str(self.server.server_port):
                return self.send_error(403)
            p = root / "state.json"
            current = json.loads(p.read_text())["current"] if p.exists() else None
            if current:
                site = root / current["version"]
                name = unquote(urlsplit(self.path).path).lstrip("/") or "index.html"
                file = (site / name).resolve()
                if not file.is_relative_to(site) or not file.is_file():
                    return self.send_error(404)
                data = file.read_bytes()
                self.send_response(200)
                self.send_header("X-Release", current["version"])
                self.send_header(
                    "Content-Type",
                    mimetypes.guess_type(name)[0] or "application/octet-stream",
                )
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                return self.wfile.write(data)
            if root.name != "news":
                return self.send_error(503)
        if self.path.split("?")[0] not in ("/", "/index.html"):
            return self.send_error(404)
        self.send((self.server.root / "index.html").read_bytes(), "text/html")

    def do_POST(self):
        if getattr(self.server, "release", None) and self.server.release.name != "news":
            return self.send_error(404)
        if self.path != "/api/translate":
            return self.send_error(404)
        host = "127.0.0.1:" + str(self.server.server_port)
        if (
            self.headers.get("Host") != host
            or self.headers.get("Origin") != "http://" + host
        ):
            return self.send_error(403)
        try:
            n = int(self.headers["Content-Length"])
            if not 0 < n <= 180000:
                raise ValueError()
            values = translate(json.loads(self.rfile.read(n))["texts"])
            self.send(
                json.dumps({"translations": values}, ensure_ascii=False).encode(),
                "application/json",
            )
        except (ValueError, KeyError, TypeError):
            self.send_error(400)
        except Exception as e:
            print(e, flush=True)
            self.send_error(503)


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler)
    if sys.argv[2:3] == ["--release"]:
        srv.release = Path(sys.argv[3])
        srv.root = srv.release / "unpublished"
    else:
        srv.root = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else Path.cwd()
    srv.serve_forever()
