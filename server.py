"""HTTP demo (loopback by default), runnable with Python 3.11+."""
from argparse import ArgumentParser, ArgumentTypeError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sqlite3
from threading import Lock
from time import monotonic, perf_counter
from returns_agent import Agent, ROOT


class _ChatRateLimit:
    burst = 30
    per_second = 120 / 60

    def __init__(self):
        self._tokens = self.burst
        self._updated = monotonic()
        self._lock = Lock()

    def admit(self):
        with self._lock:
            now = monotonic()
            self._tokens = min(self.burst, self._tokens + (now - self._updated) * self.per_second)
            self._updated = now
            if self._tokens < 1:
                return False
            self._tokens -= 1
            return True


_public_chat_limit = _ChatRateLimit()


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

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def send(self, response, status=200, media="application/json; charset=utf-8", *, retry_after=None):
            if not isinstance(response, bytes):
                response = json.dumps(response,ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type",media)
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
                self.send({"status":"ok","intent_backend":getattr(agent.model, "source", "offline")})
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
            self.send(path.read_bytes(),media=media+"; charset=utf-8")

        do_HEAD = do_GET

        def do_POST(self):
            t = perf_counter()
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
            if public_preview and not _public_chat_limit.admit():
                self.send({"error":"Preview rate limit reached. Please try again."},429,retry_after=1)
                return
            try:
                n = int(self.headers.get("Content-Length","0"))
                if not 0 < n <= 8192 or self.headers.get_content_type()!="application/json":
                    self.send({"error":"Expected a JSON body up to 8 KB"},400)
                    return
                body = json.loads(self.rfile.read(n))
                if not isinstance(body,dict) or set(body)-{"session","message","action","value","locale"}:
                    raise ValueError()
                for key,val in body.items():
                    if val is not None and not isinstance(val,str):
                        raise ValueError()
                    if isinstance(val,str) and len(val) > {"message":1000,"value":128}.get(key,64):
                        raise ValueError()
                if body.get("action") not in {None,"start","chat","example","resume","present","item","change","reset","cancel","human","confirm","condition_ok","condition_no"}:
                    raise ValueError()
                result = agent.turn(sid=body.get("session"), message=body.get("message") or "",
                                    action=body.get("action"), value=body.get("value"), locale=body.get("locale"))
            except (ValueError,TypeError):
                self.send({"error":"Invalid chat request. Please try again."},400)
                return
            except (OSError, sqlite3.Error):
                print("return_store_unavailable", flush=True)
                self.send({"error":"The demo store is unavailable. Please try again."},503)
                return
            self.send(result)
            print(f"chat_stage={result['stage']} locale={result['locale']} intake={result['intake_source']} elapsed_ms={1000*(perf_counter()-t):.0f}",flush=True)
    return Handler


def main():
    parser = ArgumentParser()
    parser.add_argument("--port", type=int, default=os.environ.get("PORT", "8791"))
    parser.add_argument("--host", default="127.0.0.1", help="Bind address; non-loopback must be explicit")
    parser.add_argument("--https-origin", type=https_origin, default=os.environ.get("APP_HTTPS_ORIGIN"))
    parser.add_argument("--proxy-origin", type=proxy_origin, default=os.environ.get("APP_PROXY_ORIGIN"))
    parser.add_argument("--returns", type=Path, default=ROOT/".runtime"/"returns.sqlite3")
    parser.add_argument("--public-preview", action="store_true", help="Enable the shared chat rate limit for a public synthetic preview")
    intake = parser.add_mutually_exclusive_group()
    intake.add_argument("--offline", action="store_true", help="Keep inference offline (default)")
    intake.add_argument("--vertex-intake", action="store_true", help="Permit Vertex EU for fixed fixtures and approved vocabulary cues")
    opts=parser.parse_args()
    model = None
    if opts.vertex_intake:
        from factory.vertex_intake import VertexIntent
        model = VertexIntent()
    agent=Agent(ROOT/"data/orders.json", opts.returns, model)
    origins = tuple(origin for origin in (opts.https_origin, opts.proxy_origin) if origin)
    handler = make_handler(agent, extra_origins=origins, public_preview=opts.public_preview)
    with ThreadingHTTPServer((opts.host,opts.port),handler) as server:
        print(f"Listening at http://{opts.host}:{server.server_port}",flush=True)
        server.serve_forever()

if __name__=="__main__":
    main()
