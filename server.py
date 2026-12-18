"""HTTP demo (loopback by default), runnable with Python 3.11+."""
from argparse import ArgumentParser, ArgumentTypeError
from functools import lru_cache
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sqlite3
from threading import Lock
from time import monotonic
from lou_orchestrator import workflow
from lou_orchestrator.guards import InvalidAnswer, unique_object
from lou_orchestrator.runtime import Busy, Trace, Unavailable
from returns_agent import Agent, ROOT, SessionCapacity


class _ChatRateLimit:
    def __init__(self, burst=30, per_minute=120):
        self.burst = burst
        self.per_second = per_minute / 60
        self._tokens = self.burst
        self._updated = monotonic()
        self._blocked_until = 0
        self._lock = Lock()

    def backoff(self):
        with self._lock:
            self._blocked_until = monotonic() + 3

    def admit(self):
        with self._lock:
            now = monotonic()
            self._tokens = min(self.burst, self._tokens + (now - self._updated) * self.per_second)
            self._updated = now
            if now < self._blocked_until or self._tokens < 1:
                return False
            self._tokens -= 1
            return True


_public_chat_limit = _ChatRateLimit()
_inference_limit = _ChatRateLimit(burst=10, per_minute=12)


def _accepts_gzip(headers):
    for value in headers.get_all("Accept-Encoding", []):
        for coding in value.split(","):
            match = re.fullmatch(r"gzip(?:\s*;\s*q\s*=\s*(0(?:\.\d{0,3})?|1(?:\.0{0,3})?))?",
                                 coding.strip(), re.I | re.ASCII)
            if match:
                return match[1] is None or float(match[1]) > 0
    return False


@lru_cache(maxsize=2)
def _gzip_asset(content):
    return gzip.compress(content, compresslevel=6, mtime=0)


def https_origin(value):
    match = re.fullmatch(r"https://[a-z0-9-]+(?:\.[a-z0-9-]+)*(?::([1-9][0-9]{0,4}))?", value)
    if not match or (match[1] and (int(match[1]) > 65535 or match[1] == "443")):
        raise ArgumentTypeError("expected an exact lowercase HTTPS origin without a path or default port")
    return value


def proxy_origin(value):
    match = re.fullmatch(r"http://(?:localhost|127\.0\.0\.1):([1-9][0-9]{0,4})", value)
    if not match or int(match[1]) > 65535 or match[1] == "80":
        raise ArgumentTypeError("expected a localhost or 127.0.0.1 HTTP origin with a non-default port")
    return value


def make_handler(agent, *, extra_origins=(), public_preview=False):
    extra_origins = frozenset(extra_origins)
    local_limit = _ChatRateLimit()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def send(self, response, status=200, media="application/json; charset=utf-8", *,
                 retry_after=None, compressible=False):
            if not isinstance(response, bytes):
                response = json.dumps(response,ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type",media)
            if compressible:
                self.send_header("Vary", "Accept-Encoding")
                if _accepts_gzip(self.headers):
                    response = _gzip_asset(response)
                    self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length",str(len(response)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            if retry_after is not None:
                self.send_header("Retry-After", str(retry_after))
                self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(response)

        def do_GET(self):
            if self.path == "/health":
                self.send({"status":"ok","intent_backend":"vertex_gemini"})
                return
            public = {
                "/": ("index.html", "text/html"),
                "/app.js": ("app.js", "text/javascript"),
                "/style.css": ("style.css", "text/css"),
                "/favicon.svg": ("favicon.svg", "image/svg+xml"),
                "/favicon.ico": ("favicon.svg", "image/svg+xml"),
            }
            if self.path not in public:
                self.send({"error":"Not found"},404)
                return
            name,media = public[self.path]
            path = ROOT/"frontend"/name
            if not path.exists():
                self.send({"error":"Run npm ci && npm run build first."},503)
                return
            self.send(path.read_bytes(), media=media+"; charset=utf-8", compressible=name in {"app.js", "style.css"})

        do_HEAD = do_GET

        def do_POST(self):
            if self.path != "/api/chat":
                self.send({"error":"Not found"},404)
                return
            origins = self.headers.get_all("Origin", [])
            allowed = extra_origins | {
                f"http://127.0.0.1:{self.server.server_port}",
                f"http://localhost:{self.server.server_port}",
            }
            if (len(origins) > 1 or (origins and origins[0] not in allowed)
                    or any(site.strip().lower() == "cross-site"
                           for site in self.headers.get_all("Sec-Fetch-Site", []))):
                self.send({"error":"Unexpected origin"},403)
                return
            trace = Trace()

            def reject(status, code):
                trace.log("final", code)
                self.send({"error": code, "turn_id": trace.turn_id}, status,
                          retry_after=1 if status == 429 else None)

            if not (_public_chat_limit if public_preview else local_limit).admit():
                return reject(429, "busy")
            try:
                n = int(self.headers.get("Content-Length","0"))
                if (not 0 < n <= 8192 or self.headers.get_content_type() != "application/json"
                        or len(self.headers.get_all("Content-Length", [])) != 1 or "Transfer-Encoding" in self.headers):
                    raise ValueError()
                body = json.loads(self.rfile.read(n), object_pairs_hook=unique_object)
                result = workflow.turn(agent, body, trace, _inference_limit)
            except (Busy, SessionCapacity):
                return reject(429, "busy")
            except (ValueError, RecursionError):
                return reject(400, "invalid_request")
            except workflow.Expired:
                return reject(409, "expired")
            except TimeoutError:
                return reject(503, "timeout")
            except InvalidAnswer:
                return reject(503, "invalid_response")
            except Unavailable:
                return reject(503, "unavailable")
            except (OSError, sqlite3.Error):
                return reject(503, "store_unavailable")
            if "turn_id" in result:
                trace.log("final", "accepted")
            self.send(result)
    return Handler


def main():
    parser = ArgumentParser()
    parser.add_argument("--port", type=int, default=os.environ.get("PORT", "8791"))
    parser.add_argument("--host", default="127.0.0.1", help="Bind address; non-loopback must be explicit")
    parser.add_argument("--https-origin", type=https_origin, default=os.environ.get("APP_HTTPS_ORIGIN"))
    parser.add_argument("--proxy-origin", type=proxy_origin, default=os.environ.get("APP_PROXY_ORIGIN"))
    parser.add_argument("--returns", type=Path, default=ROOT/".runtime"/"returns.sqlite3")
    parser.add_argument("--public-preview", action="store_true", help="Enable the shared chat rate limit for a public synthetic preview")
    opts=parser.parse_args()
    agent=Agent(ROOT/"data/orders.json", opts.returns)
    origins = tuple(origin for origin in (opts.https_origin, opts.proxy_origin) if origin)
    handler = make_handler(agent, extra_origins=origins, public_preview=opts.public_preview)
    with ThreadingHTTPServer((opts.host,opts.port),handler) as server:
        print(f"Listening at http://{opts.host}:{server.server_port}",flush=True)
        server.serve_forever()

if __name__=="__main__":
    main()
