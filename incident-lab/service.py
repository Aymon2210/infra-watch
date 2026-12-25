"""Two small HTTP services. The subscriber registry writes real SQLite records.
Only synthetic lab requests; no connection to an operator or customer network.
"""
import argparse
import json
import sqlite3
import time
import urllib.request
import urllib.error
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def emit(path, **event):
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"time": utc(), **event}) + "\n")


def init_db(path):
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS activations (request_id TEXT PRIMARY KEY, subscriber TEXT NOT NULL)")


def serve(role, port, registry_port, state):
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True)
    db_path = state / "registry.sqlite"
    log_path = state / (role + ".jsonl")
    if role == "registry":
        init_db(db_path)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def answer(self, status, payload):
            raw = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path == "/health":
                self.answer(200, {"service": role, "state": "alive"})
            else:
                self.answer(404, {"error": "not_found"})

        def do_POST(self):
            if self.path != ("/activate" if role == "gateway" else "/register"):
                self.answer(404, {"error": "not_found"})
                return
            try:
                count = int(self.headers.get("Content-Length", "0"))
                if not 0 < count <= 2048:
                    raise ValueError("invalid length")
                data = json.loads(self.rfile.read(count))
                subscriber = data["subscriber"]
                if not isinstance(subscriber, str) or not subscriber.startswith("lab-") or len(subscriber) > 100:
                    raise ValueError("synthetic subscriber required")
            except (ValueError, KeyError, TypeError):
                self.answer(400, {"error": "invalid_synthetic_request"})
                return
            rid = self.headers.get("X-Request-ID") or uuid4().hex
            start = time.monotonic()
            error = None
            status = 200
            if role == "registry":
                delay = state / "delay_ms"
                # Controlled test-only delay in processing, not a fake timing metric.
                if delay.exists():
                    try:
                        time.sleep(min(int(delay.read_text()), 2000) / 1000)
                    except (ValueError, OSError):
                        pass
                db_start = time.monotonic()
                try:
                    with sqlite3.connect(db_path, timeout=0.15) as db:
                        db.execute("INSERT OR IGNORE INTO activations VALUES (?, ?)", (rid, subscriber))
                except sqlite3.OperationalError as exc:
                    error = "database_locked" if "locked" in str(exc).lower() else "database_error"
                    status = 503
                emit(log_path, service=role, request_id=rid, operation="registry_request",
                     status=status, error=error, db_write_ms=round((time.monotonic()-db_start)*1000, 2), duration_ms=round((time.monotonic()-start)*1000, 2))
            else:
                request = urllib.request.Request(
                    f"http://127.0.0.1:{registry_port}/register",
                    data=json.dumps(data).encode(), headers={"Content-Type": "application/json", "X-Request-ID": rid})
                try:
                    with urllib.request.urlopen(request, timeout=3) as response:
                        response.read()
                except urllib.error.HTTPError as exc:
                    status, error = 503, f"registry_http_{exc.code}"
                    exc.close()
                except (urllib.error.URLError, TimeoutError, OSError):
                    status, error = 503, "registry_unreachable_or_timeout"
                emit(log_path, service=role, request_id=rid, operation="call_registry",
                     status=status, error=error, duration_ms=round((time.monotonic()-start)*1000, 2))
            self.answer(status, {"request_id": rid, "result": "activated" if status == 200 else "failed", "error": error})

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        server.serve_forever()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("role", choices=["gateway", "registry"])
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--registry-port", type=int, default=0)
    p.add_argument("--state", required=True)
    a = p.parse_args()
    serve(a.role, a.port, a.registry_port, a.state)
