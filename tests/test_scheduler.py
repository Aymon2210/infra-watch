import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
import monitor
class SchedulerTests(unittest.TestCase):
    def test_independent_probes_execute_concurrently(self):
        rendezvous=threading.Barrier(2,timeout=2)
        stop=threading.Event()
        results=[]
        def fake_probe(target):
            rendezvous.wait()
            return {"service":target["name"],"checked_at":monitor.utcnow(),"healthy":True,
                    "latency_ms":1,"detail":"OK","observation":"operational"}
        def record(db,result,threshold):
            results.append(result)
            if len(results)==2:stop.set()
        with patch.object(monitor,"probe",side_effect=fake_probe),patch.object(monitor,"record",side_effect=record):
            monitor.monitor_loop("unused",[{"name":"one"},{"name":"two"}],.02,2,stop)
        self.assertEqual({r["service"] for r in results},{"one","two"})
        self.assertTrue(all(r["healthy"] for r in results))
if __name__=="__main__":unittest.main()
