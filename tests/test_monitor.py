import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from monitor import initialize, record, snapshot, probe, quantile, load_targets, history_csv

class Endpoint(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.path == "/ok" else 503)
        self.end_headers()
    def log_message(self, *args): pass

class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.db=str(Path(self.temp.name)/"lab.db")
        initialize(self.db)
        self.server=ThreadingHTTPServer(("127.0.0.1",0),Endpoint)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.base=f"http://127.0.0.1:{self.server.server_port}"
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.temp.cleanup()
    def check(self,path,name="demo",threshold=2,**opts):
        r=probe({"name":name,"url":self.base+path,**opts});record(self.db,r,threshold);return r
    def status(self,name="demo"):
        return next(s for s in snapshot(self.db)["services"] if s["service"]==name)
    def test_initial_unknown_then_healthy(self):
        self.assertTrue(self.check("/ok")["healthy"]);self.assertEqual(self.status()["state"],"unknown")
        self.check("/ok");self.assertEqual(self.status()["state"],"operational")
        self.assertEqual(self.status()["uptime_pct"],100)
    def test_single_failure_does_not_open_incident(self):
        self.check("/ok");self.check("/ok");self.check("/fail");self.check("/ok")
        self.assertEqual(snapshot(self.db)["incidents"],[])
        self.assertEqual(self.status()["state"],"operational")
    def test_confirmed_incident_and_recovery(self):
        self.check("/ok");self.check("/ok")
        with self.assertLogs("infra-watch",level="WARNING"):
            self.check("/fail");self.check("/fail");self.check("/fail");self.check("/ok")
            self.assertEqual(self.status()["state"],"down")
            self.check("/ok")
        incidents=snapshot(self.db)["incidents"]
        self.assertEqual(len(incidents),1);self.assertIsNotNone(incidents[0]["closed_at"]);self.assertEqual(self.status()["state"],"operational")
    def test_upgrade_degraded_to_down_does_not_duplicate(self):
        self.check("/ok",threshold=1)
        self.check("/ok",threshold=1,warn_ms=.000001)
        self.check("/fail",threshold=1)
        incidents=snapshot(self.db)["incidents"]
        self.assertEqual(len(incidents),1);self.assertEqual(incidents[0]["severity"],"down")
    def test_targets_are_separate(self):
        self.check("/ok","one",1);self.check("/fail","two",1)
        self.assertEqual([s["state"] for s in snapshot(self.db)["services"]],["operational","down"])
    def test_tcp_probe(self):
        r=probe({"name":"path","type":"tcp","host":"127.0.0.1","port":self.server.server_port})
        self.assertTrue(r["healthy"])
    def test_window(self):
        for _ in range(4):self.check("/ok")
        self.assertEqual(len(snapshot(self.db,window=2)["services"][0]["history"]),2)
    def test_quantile(self):
        self.assertEqual(quantile(list(range(1,101))),95);self.assertIsNone(quantile([]))
    def test_config_rejects_duplicate_names(self):
        p=Path(self.temp.name)/"targets.json";p.write_text('[{"name":"x","url":"http://127.0.0.1"},{"name":"x","url":"http://127.0.0.1"}]')
        with self.assertRaises(ValueError):load_targets(p)
    def test_csv_export(self):
        self.check("/ok")
        content=history_csv(self.db,[{"name":"demo"}]).decode()
        self.assertIn("demo,",content);self.assertIn("checked_at_utc",content)

if __name__=="__main__":unittest.main()
