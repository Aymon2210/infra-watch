"""Exercise real HTTP/TCP checks and the local status API end to end."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]

def run():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        p1, p2, api = port(), port(), port()
        targets = [
            {"name":"Directory","type":"http","url":f"http://127.0.0.1:{p1}/health","warn_ms":500},
            {"name":"Support","type":"http","url":f"http://127.0.0.1:{p2}/health","warn_ms":500},
            {"name":"Network","type":"tcp","host":"127.0.0.1","port":p1}
        ]
        config = tmp/"targets.json"
        config.write_text(json.dumps(targets))
        procs = []
        def launch(script, args, env=None):
            procs.append(subprocess.Popen([sys.executable, str(ROOT/script), *args],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL))
        def get(path):
            with urllib.request.urlopen(f"http://127.0.0.1:{api}{path}", timeout=2) as r:
                return r.read()
        def wait(expected):
            end = time.monotonic()+15
            while time.monotonic()<end:
                try:
                    data=json.loads(get("/api/status"))
                    states={s["service"]:s["state"] for s in data["services"]}
                    if states=={"Directory":expected,"Support":"operational","Network":"operational"}:
                        return data
                except OSError:
                    pass
                time.sleep(.1)
            raise AssertionError(f"Did not reach {expected}")
        try:
            for p in (p1,p2):
                launch("demo_service.py",["--port",str(p)],{**os.environ,"FAILURE_FLAG":str(tmp/f"down{p}"),"SLOW_FLAG":str(tmp/f"slow{p}")})
            launch("monitor.py",["--port",str(api),"--config",str(config),"--db",str(tmp/"history.db"),"--interval",".2"])
            wait("operational")
            (tmp/f"slow{p1}").touch()
            wait("degraded")
            (tmp/f"down{p1}").touch()
            down=wait("down")
            assert len(down["incidents"])==1 and down["incidents"][0]["severity"]=="down"
            (tmp/f"slow{p1}").unlink(); (tmp/f"down{p1}").unlink()
            final=wait("operational")
            assert len(final["incidents"])==1 and final["incidents"][0]["closed_at"]
            for path in ("/","/dashboard.css","/dashboard.js","/api/export","/health"):
                assert get(path)
            print("PASS: HTTP/TCP, degradation, outage, incident deduplication, recovery, assets and CSV")
        finally:
            for p in procs: p.terminate()
            for p in procs:
                try: p.wait(timeout=3)
                except subprocess.TimeoutExpired: p.kill();p.wait()
if __name__=="__main__": run()
