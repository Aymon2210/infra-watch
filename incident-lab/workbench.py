"""Local-only live incident investigation UI. Uses actual test service processes."""
import argparse
import json
import os
import secrets
import sqlite3
import tempfile
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from investigate import Lab
from service import utc

ROOT = Path(__file__).resolve().parent
UNHEALTHY = {"registry_unreachable", "database_write_lock", "registry_latency", "gateway_unreachable", "slow_unlocalized", "unknown"}


class Session:
    def __init__(self, interval=2):
        self.temp = tempfile.TemporaryDirectory(prefix="infrawatch-live-")
        self.path = Path(self.temp.name)
        self.lab = Lab(self.path)
        self.mutex = threading.RLock()
        self.stop_event = threading.Event()
        self.interval = interval
        self.started = utc()
        self.history = deque(maxlen=60)
        self.timeline = deque(maxlen=40)
        self.incidents = deque(maxlen=10)
        self.active_fault = None
        self.db_lock = None
        self.open_incident = None
        self.repair_time = None
        self.current = None
        self.token = secrets.token_urlsafe(24)
        self.counter = 0
        self.revision = 0
        self.incident_number = 0
        self.last_action = "Ready"
        try:
            self.lab.start("registry")
            self.lab.start("gateway")
            self.probe()
        except BaseException:
            self.lab.close()
            self.temp.cleanup()
            raise
        self.sampler = threading.Thread(target=self.loop, name="real-probe-scheduler", daemon=True)
        self.sampler.start()

    def event(self, kind, message, at=None):
        self.revision += 1
        self.timeline.appendleft({"time": at or utc(), "kind": kind, "message": message})

    def probe(self):
        with self.mutex:
            s = self.lab.sample()
            try:
                with sqlite3.connect(self.path/"registry.sqlite", timeout=0.2) as db:
                    s["activation_persisted"] = bool(db.execute("SELECT 1 FROM activations WHERE request_id=?", (s["request_id"],)).fetchone())
            except sqlite3.Error:
                s["activation_persisted"] = None
            self.counter += 1
            self.revision += 1
            s["sequence"] = self.counter
            self.current = s
            self.history.append({"timestamp": s["timestamp"], "sequence": self.counter,
                                 "status": s["activation"]["status"],
                                 "ms": s["activation"]["duration_ms"],
                                 "persisted": s["activation_persisted"], "diagnosis": s["diagnosis"]["code"]})
            code = s["diagnosis"]["code"]
            now = time.monotonic()
            healthy = code == "healthy" and s["activation_persisted"] is True
            if not healthy and self.open_incident is None:
                self.incident_number += 1
                self.open_incident = {"id": "INC-" + str(self.incident_number).zfill(3),
                                      "started": s["timestamp"], "opened_at": now,
                                      "first_bad_sample": s, "investigated": False}
                self.event("alert", "Activation probe detected an unhealthy service.")
            if self.open_incident is not None and healthy:
                incident = self.open_incident
                incident["recovered"] = s["timestamp"]
                incident["recovered_sample"] = s
                incident["duration_ms"] = round((now-incident.pop("opened_at"))*1000, 2)
                if self.repair_time is not None:
                    incident["repair_to_probe_ms"] = round((now-self.repair_time)*1000, 2)
                self.incidents.appendleft(incident)
                self.event("recovered", "HTTP 200 and database write verified.")
                self.open_incident = None
                self.repair_time = None
            return s

    def loop(self):
        while not self.stop_event.wait(self.interval):
            try:
                self.probe()
            except Exception:
                # Keep failures of the investigator distinct from service failures.
                with self.mutex:
                    self.event("warning", "The investigator could not complete a sample.")

    def release_fault(self):
        if self.active_fault == "registry":
            self.lab.start("registry")
        elif self.active_fault == "lock":
            if self.db_lock:
                self.db_lock.rollback()
                self.db_lock.close()
                self.db_lock = None
        elif self.active_fault == "slow":
            (self.path/"delay_ms").unlink(missing_ok=True)
        self.active_fault = None

    def action(self, name):
        with self.mutex:
            if name in ("registry", "lock", "slow"):
                if self.active_fault is not None or self.open_incident is not None:
                    raise ValueError("Restore and verify the current incident before creating another.")
                if name == "registry":
                    self.lab.stop("registry")
                elif name == "lock":
                    self.db_lock = sqlite3.connect(self.path/"registry.sqlite", timeout=1, check_same_thread=False)
                    self.db_lock.execute("BEGIN IMMEDIATE")
                else:
                    (self.path/"delay_ms").write_text("650")
                self.active_fault = name
                self.last_action = {"registry": "Registry process stopped", "lock": "SQLite write transaction held",
                                    "slow": "Registry processing delay introduced"}[name]
                self.event("control", self.last_action)
                self.probe()
            elif name == "probe":
                self.last_action = "Sent a new activation probe"
                self.probe()
            elif name == "investigate":
                if self.open_incident is None:
                    raise ValueError("No open incident to investigate.")
                self.open_incident["investigated"] = True
                self.last_action = "Correlated logs and probe evidence inspected"
                self.event("diagnosis", self.current["diagnosis"]["code"].replace("_", " "))
            elif name == "restore":
                if self.active_fault is None:
                    raise ValueError("No injected fault is active.")
                self.repair_time = time.monotonic()
                self.release_fault()
                self.last_action = "Fault removed; verifying activation"
                self.event("repair", "Controlled fault removed; checking actual recovery.")
                self.probe()
            else:
                raise ValueError("Unknown action.")
            return self.snapshot()

    def snapshot(self):
        with self.mutex:
            # Clone state while the sampler cannot alter it.
            opened = None
            if self.open_incident:
                opened = {k:v for k,v in self.open_incident.items() if k != "opened_at"}
            return json.loads(json.dumps({"started": self.started, "token": self.token,
                       "interval_seconds": self.interval, "revision": self.revision, "active_fault": self.active_fault,
                       "current": self.current, "history": list(self.history),
                       "timeline": list(self.timeline), "incident": opened,
                       "closed_incidents": list(self.incidents), "last_action": self.last_action}))

    def close(self):
        self.stop_event.set()
        self.sampler.join(timeout=7)
        with self.mutex:
            if self.db_lock:
                self.db_lock.rollback()
                self.db_lock.close()
            self.lab.close()
            self.temp.cleanup()


def make_server(session, host="127.0.0.1", port=4173):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def response(self, status, content, mime="application/json"):
            data = content if isinstance(content, bytes) else json.dumps(content).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path in ("/", "/workbench", "/workbench.html"):
                self.response(200, (ROOT/"workbench.html").read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/api/state":
                self.response(200, session.snapshot())
            elif self.path == "/health":
                self.response(200, {"ok": True})
            else:
                self.response(404, {"error": "Not found"})

        def do_POST(self):
            if self.path != "/api/action":
                self.response(404, {"error": "Not found"})
                return
            if not secrets.compare_digest(self.headers.get("X-Lab-Token", ""), session.token):
                self.response(403, {"error": "Invalid local session token"})
                return
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if not 0 < n <= 1024:
                    raise ValueError("Invalid request.")
                body = json.loads(self.rfile.read(n))
                state = session.action(body["action"])
                self.response(200, state)
            except (ValueError, TypeError, KeyError) as exc:
                self.response(400, {"error": str(exc)})
            except (sqlite3.Error, RuntimeError, OSError):
                self.response(500, {"error": "The local lab could not complete this action."})

    return ThreadingHTTPServer((host, port), Handler)


def main():
    p = argparse.ArgumentParser(description="Local InfraWatch live incident workbench")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", "4173")))
    p.add_argument("--interval", type=float, default=2)
    p.add_argument("--host", choices=["127.0.0.1"], default="127.0.0.1")
    p.add_argument("--strictPort", action="store_true", help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.interval < 0.5:
        p.error("Use an interval of at least 0.5 seconds.")
    session = Session(a.interval)
    server = make_server(session, host=a.host, port=a.port)
    print(f"Live lab at http://127.0.0.1:{server.server_address[1]}/ (local only)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        session.close()


if __name__ == "__main__":
    main()
