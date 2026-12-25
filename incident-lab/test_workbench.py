"""End-to-end test of live browser-action API backed by actual test services."""
import json
import threading
import time
import unittest
from urllib import request, error
from workbench import Session, make_server


class WorkbenchTests(unittest.TestCase):
    def test_actual_incident_controls(self):
        session = Session(interval=0.5)
        server = make_server(session, port=0)
        runner = threading.Thread(target=server.serve_forever, daemon=True)
        runner.start()
        base = "http://127.0.0.1:" + str(server.server_address[1])

        def get(path):
            with request.urlopen(base + path, timeout=6) as response:
                return response.read()

        def action(name, token=session.token):
            req = request.Request(base+"/api/action", data=json.dumps({"action":name}).encode(),
                                  headers={"Content-Type":"application/json","X-Lab-Token":token})
            with request.urlopen(req,timeout=6) as response:
                return json.load(response)

        try:
            self.assertIn(b"Incident workbench", get("/"))
            initial = json.loads(get("/api/state"))
            self.assertEqual(initial["current"]["activation"]["status"], 200)
            self.assertTrue(initial["current"]["activation_persisted"])
            with self.assertRaises(error.HTTPError) as err:
                action("lock","invalid")
            self.assertEqual(err.exception.code,403)
            for fault, code in [("registry","registry_unreachable"),("lock","database_write_lock"),("slow","registry_latency")]:
                bad = action(fault)
                self.assertEqual(bad["current"]["diagnosis"]["code"],code)
                self.assertFalse(bad["incident"]["investigated"])
                with self.assertRaises(error.HTTPError) as err:
                    action("lock")
                self.assertEqual(err.exception.code,400)
                seen = action("investigate")
                self.assertTrue(seen["incident"]["investigated"])
                recovered = action("restore")
                self.assertIsNone(recovered["incident"])
                self.assertTrue(recovered["current"]["activation_persisted"])
                self.assertEqual(recovered["current"]["diagnosis"]["code"],"healthy")
            count = recovered["current"]["sequence"]
            time.sleep(0.7)
            self.assertGreater(json.loads(get("/api/state"))["current"]["sequence"],count)
            self.assertEqual(len(recovered["closed_incidents"]),3)
        finally:
            server.shutdown()
            server.server_close()
            session.close()
            runner.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
