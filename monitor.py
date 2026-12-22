"""Local lab for corporate IT monitoring, incident detection and reporting."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
import io
import json
import logging
import os
import socket
import shutil
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

LOG = logging.getLogger("infra-watch")
ROOT = Path(__file__).parent
STATES = ("operational", "degraded", "down", "unknown")


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def connect(db):
    conn = sqlite3.connect(db, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def initialize(db):
    with connect(db) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("""CREATE TABLE IF NOT EXISTS checks (
            id INTEGER PRIMARY KEY, service TEXT NOT NULL, checked_at TEXT NOT NULL,
            healthy INTEGER NOT NULL, latency_ms REAL NOT NULL, detail TEXT NOT NULL,
            observation TEXT NOT NULL DEFAULT 'operational')""")
        # Upgrade v1 history in place, preserving records.
        columns = {r["name"] for r in conn.execute("PRAGMA table_info(checks)")}
        if "observation" not in columns:
            conn.execute("ALTER TABLE checks ADD COLUMN observation TEXT DEFAULT 'operational'")
            conn.execute("UPDATE checks SET observation='down' WHERE healthy=0")
        conn.execute("CREATE INDEX IF NOT EXISTS by_service ON checks(service,id)")
        conn.execute("""CREATE TABLE IF NOT EXISTS service_state (
            service TEXT PRIMARY KEY, state TEXT NOT NULL, pending TEXT NOT NULL,
            streak INTEGER NOT NULL, updated_at TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS incidents (
            id INTEGER PRIMARY KEY, service TEXT NOT NULL, severity TEXT NOT NULL,
            opened_at TEXT NOT NULL, closed_at TEXT, detail TEXT NOT NULL)""")
        conn.execute("CREATE INDEX IF NOT EXISTS open_incidents ON incidents(service,closed_at)")


def probe(target, timeout=3):
    start = time.monotonic()
    try:
        if target.get("type") == "tcp":
            with socket.create_connection((target["host"], target["port"]), timeout=timeout):
                success, detail = True, "TCP connection successful"
        else:
            with urllib.request.urlopen(target["url"], timeout=timeout) as response:
                success, detail = 200 <= response.status < 300, f"HTTP {response.status}"
    except urllib.error.HTTPError as exc:
        success, detail = False, f"HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        success, detail = False, type(exc).__name__
    latency = round((time.monotonic() - start) * 1000, 1)
    observation = "down" if not success else "degraded" if latency > target.get("warn_ms", 500) else "operational"
    return {"service": target["name"], "checked_at": utcnow(), "healthy": success,
            "latency_ms": latency, "detail": detail, "observation": observation}


def record(db, result, threshold=2):
    """Write history and update debounced state atomically; create one incident per adverse episode."""
    service, observed, now = result["service"], result["observation"], result["checked_at"]
    with connect(db) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("""INSERT INTO checks(service,checked_at,healthy,latency_ms,detail,observation)
            VALUES (:service,:checked_at,:healthy,:latency_ms,:detail,:observation)""", result)
        prior = conn.execute("SELECT * FROM service_state WHERE service=?", (service,)).fetchone()
        state = prior["state"] if prior else "unknown"
        pending = prior["pending"] if prior else "unknown"
        streak = prior["streak"] if prior else 0
        if observed == state:
            pending, streak = state, 0
        else:
            streak = streak + 1 if pending == observed else 1
            pending = observed
            if streak >= threshold:
                old = state
                state, streak = observed, 0
                if state in ("down", "degraded"):
                    incident = conn.execute("SELECT id FROM incidents WHERE service=? AND closed_at IS NULL", (service,)).fetchone()
                    if not incident:
                        conn.execute("INSERT INTO incidents(service,severity,opened_at,detail) VALUES (?,?,?,?)",
                                     (service,state,now,result["detail"]))
                        LOG.warning("INCIDENT %s: %s",service,state)
                    elif state == "down":
                        conn.execute("UPDATE incidents SET severity='down' WHERE id=?", (incident["id"],))
                elif state == "operational" and old in ("down", "degraded"):
                    conn.execute("UPDATE incidents SET closed_at=? WHERE service=? AND closed_at IS NULL",(now,service))
                    LOG.warning("RECOVERED %s",service)
        conn.execute("""INSERT INTO service_state(service,state,pending,streak,updated_at) VALUES (?,?,?,?,?)
            ON CONFLICT(service) DO UPDATE SET state=excluded.state,pending=excluded.pending,
            streak=excluded.streak,updated_at=excluded.updated_at""",(service,state,pending,streak,now))
        conn.execute("""DELETE FROM checks WHERE service=? AND id NOT IN
            (SELECT id FROM checks WHERE service=? ORDER BY id DESC LIMIT 1000)""",(service,service))


def quantile(values,p=.95):
    if not values:
        return None
    ordered=sorted(values)
    import math
    return ordered[math.ceil(len(ordered)*p)-1]


def snapshot(db,targets=None,window=30):
    window=max(1,min(int(window),1000))
    with connect(db) as conn:
        states = {r["service"]:dict(r) for r in conn.execute("SELECT * FROM service_state")}
        configured = targets if targets is not None else [{"name":r["service"]} for r in conn.execute("SELECT DISTINCT service FROM checks ORDER BY service")]
        services=[]
        for target in configured:
            name=target["name"]
            rows=[dict(r) for r in reversed(conn.execute("""SELECT checked_at,healthy,latency_ms,detail,observation
                FROM checks WHERE service=? ORDER BY id DESC LIMIT ?""",(name,window)).fetchall())]
            last=rows[-1] if rows else {}
            state=states.get(name,{}).get("state","unknown")
            services.append({"service":name,"category":target.get("category","Application"),
                "check_type":target.get("type","http").upper(),"warn_ms":target.get("warn_ms",500),
                "depends_on":target.get("depends_on",[]), "state":state,"checked_at":last.get("checked_at"),"detail":last.get("detail","Awaiting samples"),
                "latency_ms":last.get("latency_ms"),"uptime_pct":round(100*sum(r["healthy"] for r in rows)/len(rows),2) if rows else None,
                "p95_ms":quantile([r["latency_ms"] for r in rows if r["healthy"]]),
                "history":rows})
        incidents=[dict(r) for r in conn.execute("SELECT * FROM incidents ORDER BY id DESC LIMIT 100")]
        return {"services":services,"incidents":incidents,"window":window,"generated_at":utcnow()}


def load_targets(path):
    targets=json.loads(Path(path).read_text())
    if not isinstance(targets,list) or not targets: raise ValueError("Expected nonempty list of targets")
    names=set()
    for t in targets:
        if not isinstance(t,dict) or not isinstance(t.get("name"),str) or not t["name"] or t["name"] in names: raise ValueError("Target names must be unique")
        names.add(t["name"])
        if t.get("type","http")=="tcp":
            if not isinstance(t.get("host"),str) or not isinstance(t.get("port"),int) or not 1<=t["port"]<=65535: raise ValueError("Invalid TCP host/port")
        elif t.get("type","http")=="http":
            if not isinstance(t.get("url"),str) or urlparse(t["url"]).scheme not in ("http","https") or not urlparse(t["url"]).hostname: raise ValueError("Target URL must be HTTP or HTTPS")
        else: raise ValueError("Unsupported probe type")
        if not isinstance(t.get("warn_ms",500),(int,float)) or t.get("warn_ms",500)<=0: raise ValueError("warn_ms must be positive")
    for t in targets:
        deps=t.get("depends_on",[])
        if not isinstance(deps,list) or any(not isinstance(d,str) or d not in names or d==t["name"] for d in deps):
            raise ValueError("Invalid dependency")
    return targets


def monitor_loop(db,targets,interval,threshold,stop):
    # Independent, bounded probes avoid head-of-line blocking when one service is slow.
    # Persist results on the scheduler thread to keep SQLite writes serialized.
    with ThreadPoolExecutor(max_workers=min(8,len(targets))) as pool:
        while not stop.is_set():
            start=time.monotonic()
            tasks={pool.submit(probe,target):target for target in targets}
            for future in as_completed(tasks):
                if stop.is_set(): return
                target=tasks[future]
                try:
                    result=future.result()
                except Exception as exc:
                    LOG.exception("Unexpected probe failure: %s",target["name"])
                    result={"service":target["name"],"checked_at":utcnow(),"healthy":False,
                        "latency_ms":0,"detail":type(exc).__name__,"observation":"down"}
                record(db,result,threshold)
            stop.wait(max(0,interval-(time.monotonic()-start)))


def history_csv(db,targets):
    out=io.StringIO()
    writer=csv.writer(out)
    writer.writerow(["service","checked_at_utc","healthy","latency_ms","observation","detail"])
    with connect(db) as conn:
        for target in targets:
            writer.writerows(conn.execute("SELECT service,checked_at,healthy,latency_ms,observation,detail FROM checks WHERE service=? ORDER BY id DESC LIMIT 1000",(target["name"],)))
    return out.getvalue().encode()


# Read-only monitoring host telemetry; /proc can reflect the host in containers.
_resource_lock=threading.Lock()
_prior_cpu=None
def resource_metrics():
    global _prior_cpu
    cpu=None; ram=None
    with _resource_lock:
        try:
            fields=list(map(int,Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
            total=sum(fields);idle=fields[3]+fields[4]
            if _prior_cpu is not None:
                dt=total-_prior_cpu[0]; di=idle-_prior_cpu[1]
                if dt>0: cpu=round(max(0,min(100,100*(dt-di)/dt)),1)
            _prior_cpu=(total,idle)
        except (OSError,ValueError,IndexError): pass
    try:
        mem={line.split(":")[0]:int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines() if len(line.split())>=2}
        if mem.get("MemTotal",0)>0 and "MemAvailable" in mem:
            ram=round(100*(1-mem["MemAvailable"]/mem["MemTotal"]),1)
    except (OSError,ValueError,IndexError): pass
    disk=shutil.disk_usage(ROOT)
    return {"cpu_pct":cpu,"memory_pct":ram,"disk_pct":round(100*disk.used/disk.total,1),
            "source":"Monitoring host OS /proc and workspace filesystem; container namespace may differ."}


def check_freshness(services, interval, generated_at):
    """Freshness is separate from endpoint health; stale samples are not evidence of an outage."""
    now = datetime.fromisoformat(generated_at)
    max_age = max(15, interval * 3)
    for service in services:
        stamp = service.get("checked_at")
        age = max(0, (now - datetime.fromisoformat(stamp)).total_seconds()) if stamp else None
        service["sample_age_seconds"] = round(age, 1) if age is not None else None
        service["freshness"] = "awaiting" if age is None else "stale" if age > max_age else "fresh"
    return {"max_age_seconds": max_age, "stale": sum(s["freshness"] == "stale" for s in services),
            "awaiting": sum(s["freshness"] == "awaiting" for s in services)}


def handler_for(db,targets,interval=10):
    assets={"/":("dashboard.html","text/html; charset=utf-8"),"/dashboard.css":("dashboard.css","text/css; charset=utf-8"),"/dashboard.js":("dashboard.js","text/javascript; charset=utf-8")}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path=urlparse(self.path)
            headers={}
            if path.path in assets:
                file,content=assets[path.path];body=(ROOT/file).read_bytes()
            elif path.path=="/api/status":
                try: window=int(parse_qs(path.query).get("window",["30"])[0])
                except ValueError: self.send_error(400,"Invalid window");return
                status=snapshot(db,targets,window);status["resources"]=resource_metrics()
                status["freshness"]=check_freshness(status["services"],interval,status["generated_at"])
                body,content=json.dumps(status).encode(),"application/json"
            elif path.path=="/api/export":
                body,content=history_csv(db,targets),"text/csv; charset=utf-8"
                headers["Content-Disposition"]='attachment; filename="infrawatch-checks.csv"'
            elif path.path=="/health":
                body,content=b'{"status":"ok"}',"application/json"
            else:
                self.send_error(404);return
            self.send_response(200)
            for k,v in {"Content-Type":content,"Content-Length":str(len(body)),"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",**headers}.items(): self.send_header(k,v)
            self.end_headers();self.wfile.write(body)
        def log_message(self,fmt,*args): LOG.debug(fmt,*args)
    return Handler


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config",default=os.getenv("MONITOR_CONFIG",str(ROOT/"services.json")))
    p.add_argument("--db",default=os.getenv("MONITOR_DB","state/checks.db"))
    p.add_argument("--host",default=os.getenv("MONITOR_HOST","127.0.0.1"))
    p.add_argument("--port",type=int,default=8080)
    p.add_argument("--interval",type=float,default=10)
    p.add_argument("--threshold",type=int,default=2)
    a=p.parse_args()
    if a.interval<=0 or a.threshold<1: p.error("positive interval and threshold required")
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    targets=load_targets(a.config)
    Path(a.db).parent.mkdir(parents=True,exist_ok=True)
    initialize(a.db)
    stop=threading.Event()
    work=threading.Thread(target=monitor_loop,args=(a.db,targets,a.interval,a.threshold,stop),daemon=True)
    with ThreadingHTTPServer((a.host,a.port),handler_for(a.db,targets,a.interval)) as server:
        work.start();LOG.info("Dashboard: http://%s:%s",a.host,a.port)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
        finally: stop.set();work.join(timeout=5)

if __name__=="__main__": main()
