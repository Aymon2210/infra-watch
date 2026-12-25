import json
import unittest
from pathlib import Path
from investigate import classify, run

class TestDiagnosis(unittest.TestCase):
    def test_unknown_does_not_guess_root_cause(self):
        s = {"gateway_tcp":{"reachable":True}, "registry_tcp":{"reachable":True},
             "activation":{"status":503,"duration_ms":20}, "trace":[]}
        self.assertEqual(classify(s)["code"], "unknown")

    def test_slow_without_downstream_evidence(self):
        s = {"gateway_tcp":{"reachable":True}, "registry_tcp":{"reachable":True},
             "activation":{"status":200,"duration_ms":800}, "trace":[]}
        self.assertEqual(classify(s)["code"], "slow_unlocalized")

    def test_real_incident_lifecycle(self):
        data = run()
        self.assertEqual([x["observed"]["diagnosis"]["code"] for x in data["incidents"]],
                         ["registry_unreachable", "database_write_lock", "registry_latency"])
        for case in data["incidents"]:
            with self.subTest(case=case["name"]):
                self.assertTrue(case["before"]["activation_persisted"])
                self.assertTrue(case["recovered"]["activation_persisted"])
                self.assertEqual(case["recovered"]["diagnosis"]["code"], "healthy")
                for step in ("before", "observed", "recovered"):
                    sample = case[step]
                    self.assertTrue(all(e["request_id"] == sample["request_id"] for e in sample["trace"]))
                self.assertGreaterEqual(case["detection_elapsed_ms"], 0)
                self.assertGreaterEqual(case["recovery_verified_ms"], 0)
        lock = data["incidents"][1]["observed"]
        self.assertTrue(lock["registry_tcp"]["reachable"])
        self.assertEqual(lock["activation"]["status"], 503)
        self.assertFalse(lock["activation_persisted"])
        self.assertTrue(any(e["error"] == "database_locked" for e in lock["trace"]))

if __name__ == "__main__":
    unittest.main()
