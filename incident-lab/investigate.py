"""Run controlled incidents and derive diagnoses from objective observations."""
import argparse
import json
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error
from pathlib import Path
from uuid import uuid4
from service import utc

ROOT = Path(__file__).resolve().parent
SLOW_MS = 300


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def tcp(port):
    start = time.monotonic()
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            pass
        state = True
    except OSError:
        state = False
    return {"reachable": state, "duration_ms": round((time.monotonic()-start)*1000, 2)}


def http(port, path, rid=None):
    start = time.monotonic()
    data = json.dumps({"subscriber": "lab-subscriber"}).encode() if rid else None
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data,
                                 headers={"Content-Type": "application/json", "X-Request-ID": rid or ""})
    try:
        with urllib.request.urlopen(req, timeout=4) as res:
            code, body = res.status, json.load(res)
    except urllib.error.HTTPError as exc:
        code, body = exc.code, json.load(exc)
        exc.close()
    except (urllib.error.URLError, TimeoutError, OSError):
        code, body = None, {"error": "unreachable_or_timeout"}
    return {"status": code, "duration_ms": round((time.monotonic()-start)*1000, 2), "body": body}


def find_events(state, rid):
    events = []
    for role in ("gateway", "registry"):
        file = state / (role + ".jsonl")
        if file.exists():
            for line in file.read_text().splitlines():
                try:
                    event = json.loads(line)
                    if event["request_id"] == rid:
                        events.append(event)
                except (ValueError, KeyError):
                    continue
    return sorted(events, key=lambda e: e["time"])


def classify(sample):
    """Do not read fault controls or scenario labels; use measured signals."""
    g, r, call = sample["gateway_tcp"], sample["registry_tcp"], sample["activation"]
    records = sample["trace"]
    evidence = []
    if not g["reachable"]:
        return {"code": "gateway_unreachable", "confidence": "suspected",
                "evidence": ["Gateway TCP probe failed."],
                "next_step": "Verify process status or network path; TCP alone cannot distinguish them."}
    if call["status"] == 503 and not r["reachable"] and any(e.get("error") == "registry_unreachable_or_timeout" for e in records):
        return {"code": "registry_unreachable", "confidence": "localized",
                "evidence": ["Gateway accepted TCP and returned HTTP 503.", "Registry TCP probe failed.", "Correlated gateway log recorded registry connection failure."],
                "next_step": "Inspect registry process and network path. Restart only after verifying the failed component."}
    if call["status"] == 503 and r["reachable"] and any(e.get("error") == "database_locked" for e in records):
        return {"code": "database_write_lock", "confidence": "direct_error",
                "evidence": ["Gateway and registry TCP probes succeeded.", "Activation returned HTTP 503.", "Correlated registry log reports a real SQLite lock error."],
                "next_step": "Identify and release the blocking transaction; verify successful writes."}
    if call["status"] == 200 and call["duration_ms"] >= SLOW_MS:
        span = next((e for e in records if e["service"] == "registry"), None)
        if span and span["duration_ms"] >= SLOW_MS:
            return {"code": "registry_latency", "confidence": "localized",
                    "evidence": ["Activation succeeded but exceeded the lab latency threshold.", f"Registry request took {span['duration_ms']} ms; the database write portion took {span.get('db_write_ms', 'unknown')} ms."],
                    "next_step": "Compare registry processing with database write time; inspect registry logs and resource metrics. Timing localizes the bottleneck but does not establish the ultimate cause."}
        return {"code": "slow_unlocalized", "confidence": "suspected", "evidence": ["Activation exceeded the latency threshold."], "next_step": "Collect downstream timing evidence."}
    if call["status"] == 200:
        return {"code": "healthy", "confidence": "observed", "evidence": ["Activation returned HTTP 200 within the lab latency threshold."], "next_step": "Continue monitoring."}
    return {"code": "unknown", "confidence": "insufficient", "evidence": [f"HTTP status {call['status']}; evidence cannot isolate the cause."],
            "next_step": "Inspect correlated logs and verify monitoring integrity."}


def sample(state, gate, reg):
    rid = uuid4().hex[:16]
    result = {"timestamp": utc(), "request_id": rid,
              "gateway_tcp": tcp(gate), "registry_tcp": tcp(reg),
              "gateway_health": http(gate, "/health"), "registry_health": http(reg, "/health"),
              "activation": http(gate, "/activate", rid)}
    result["trace"] = find_events(state, rid)
    result["diagnosis"] = classify(result)
    return result


class Lab:
    def __init__(self, state):
        self.state = state
        self.reg, self.gate = free_port(), free_port()
        while self.gate == self.reg:
            self.gate = free_port()
        self.processes = {}

    def start(self, role):
        port = self.reg if role == "registry" else self.gate
        self.processes[role] = subprocess.Popen(
            [sys.executable, str(ROOT/"service.py"), role, "--port", str(port),
             "--registry-port", str(self.reg), "--state", str(self.state)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic()+4
        while time.monotonic() < deadline:
            if http(port, "/health")["status"] == 200:
                return
            if self.processes[role].poll() is not None:
                raise RuntimeError(f"{role} exited before ready")
            time.sleep(0.05)
        raise RuntimeError(f"{role} not ready")

    def stop(self, role):
        p = self.processes.pop(role, None)
        if p is not None:
            p.terminate()
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()

    def sample(self):
        return sample(self.state, self.gate, self.reg)

    def close(self):
        for role in list(self.processes):
            self.stop(role)


def run():
    with tempfile.TemporaryDirectory(prefix="infrawatch-") as temp:
        state = Path(temp)
        lab = Lab(state)
        cases = []
        try:
            lab.start("registry")
            lab.start("gateway")
            def drill(name, expected, inject, restore, truth):
                before = lab.sample()
                assert before["diagnosis"]["code"] == "healthy", before
                t0 = time.monotonic()
                started = utc()
                inject()
                injected = utc()
                try:
                    observed = lab.sample()
                    detection_ms = round((time.monotonic()-t0)*1000, 2)
                    assert observed["diagnosis"]["code"] == expected, observed
                finally:
                    t1 = time.monotonic()
                    restoring = utc()
                    restore()
                recovered = lab.sample()
                recovery_ms = round((time.monotonic()-t1)*1000, 2)
                assert recovered["diagnosis"]["code"] == "healthy", recovered
                cases.append({"name": name, "controlled_fault": truth, "started": started,
                              "injected": injected, "restoring": restoring,
                              "before": before, "observed": observed, "recovered": recovered,
                              "detection_elapsed_ms": detection_ms, "recovery_verified_ms": recovery_ms})
            drill("Registry process terminated", "registry_unreachable", lambda: lab.stop("registry"),
                  lambda: lab.start("registry"), "Registry OS process stopped; loopback TCP connection refused.")
            lock = sqlite3.connect(state/"registry.sqlite", timeout=1)
            try:
                drill("Database write blocked", "database_write_lock",
                      lambda: lock.execute("BEGIN IMMEDIATE"), lock.rollback,
                      "A separate SQLite connection intentionally held a write transaction.")
            finally:
                lock.close()
            delay = state/"delay_ms"
            drill("Slow registry requests", "registry_latency", lambda: delay.write_text("650"),
                  lambda: delay.unlink(missing_ok=True), "Registry deliberately waited 650 ms before writing. Not a measured CPU or database overload.")
            with sqlite3.connect(state/"registry.sqlite") as db:
                rows = db.execute("SELECT request_id FROM activations").fetchall()
            committed = {row[0] for row in rows}
            for case in cases:
                for key in ("before", "observed", "recovered"):
                    observed_sample = case[key]
                    observed_sample["activation_persisted"] = observed_sample["request_id"] in committed
                    assert observed_sample["activation_persisted"] == (observed_sample["activation"]["status"] == 200)
            return {"schema": 1, "generated_at": utc(), "source": "Actual local Python subprocess and SQLite drill; synthetic subscriber only",
                    "latency_threshold_ms": SLOW_MS, "incident_count": len(cases), "incidents": cases,
                    "limitations": ["Immediate probe after injected fault, not continuous production on-call MTTD.",
                                    "Recovery measurement includes restore action and successful verification request.",
                                    "A short test run is not a production SLA or statistical benchmark.",
                                    "Diagnostics use correlated application logs and two TCP probes, not a full distributed tracing platform."]}
        finally:
            lab.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, default=ROOT/"evidence.json")
    args = p.parse_args()
    evidence = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2)+"\n")
    for case in evidence["incidents"]:
        print(case["name"], "→", case["observed"]["diagnosis"]["code"], "→", case["recovered"]["diagnosis"]["code"])
    print(f"Verified {evidence['incident_count']} real drills; evidence at {args.output}")
