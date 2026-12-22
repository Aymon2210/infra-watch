import unittest
from monitor import check_freshness

class FreshnessTest(unittest.TestCase):
    def test_stale_and_awaiting_are_not_outages(self):
        rows=[{"checked_at":"2026-12-22T00:00:00+00:00","state":"operational"},
              {"checked_at":"2026-12-22T00:00:39+00:00","state":"down"},
              {"checked_at":None,"state":"unknown"}]
        result=check_freshness(rows,10,"2026-12-22T00:00:40+00:00")
        self.assertEqual([r["freshness"] for r in rows],["stale","fresh","awaiting"])
        self.assertEqual(result,{"stale":1,"awaiting":1,"max_age_seconds":30})
        self.assertEqual(rows[0]["state"],"operational")

if __name__=="__main__": unittest.main()
