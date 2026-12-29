import copy
import tempfile
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path

import apply
import crm as crm_module
import pipeline
import scraper
from matcher import norm_name, norm_street
from store import Store
from tests.fake_server import Handler, fresh


class SyncTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        base = f"http://127.0.0.1:{cls.server.server_port}"
        scraper.BASE = crm_module.BASE = base
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Handler.db, Handler.writes, Handler.fail_patch, Handler.listed = fresh(), [], False, 9
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "s.db")
        self.crm = crm_module.Crm("test")
        pipeline.run(self.store, self.crm)

    def tearDown(self):
        self.store.db.close()
        self.tmp.cleanup()

    def pending(self):
        return self.store.list("pending")

    def of(self, account_id):
        return next(p for p in self.pending() if p["account_id"] == account_id)

    def approve_all(self):
        for p in self.pending():
            apply.approve(self.store, self.crm, p["key"])

    def test_check_never_writes(self):
        self.assertEqual(Handler.writes, [])

    def test_untouched_accounts(self):
        ids = {p["account_id"] for p in self.pending()}
        self.assertTrue(ids.isdisjoint({"USQ", "AMB", "MAP", "MA2", "ER1", "SA2", "OW1"}))

    def test_final_state(self):
        before = copy.deepcopy(Handler.db)
        self.approve_all()
        self.assertEqual(self.store.list("failed"), [])
        db = Handler.db
        self.assertEqual(db["LIM"]["parent_id"], "BELL")
        self.assertEqual(db["FIN"]["parent_id"], "BELL")
        self.assertEqual((db["KE1"]["parent_id"], db["KE1"]["name"]), ("BELL", "Bellhaven of Kettering"))
        for loser, keeper in {"KE2": "KE1", "KE3": "KE1", "OW2": "OW1", "ER2": "ER1"}.items():
            self.assertEqual((db[loser]["duplicate_of_account"], db[loser]["status"]), (keeper, "Inactive"))
        self.assertEqual(db["CHE"]["name"], "Bellhaven of Chesterton")
        self.assertEqual((db["COL"]["status"], db["COL"]["parent_id"]), ("Needs Review", "BELL"))
        # Billing SOP: only the link changes on the old account.
        new = db[db["TIF"]["chow_current_account"]]
        self.assertEqual((new["name"], new["parent_id"]), ("Bellhaven of Tiffin", "BELL"))
        self.assertEqual({**db["TIF"], "chow_current_account": None}, before["TIF"])
        self.assertEqual({**db["SAN"], "chow_current_account": None}, before["SAN"])
        self.assertEqual(db["SAN"]["chow_current_account"], "SA2")
        self.assertEqual(sorted(a["name"] for k, a in db.items() if k.startswith("NEW")),
                         ["Amberly Manor", "Bellhaven at Union Square", "Bellhaven of Tiffin"])

    def test_rerun_after_approval_is_quiet(self):
        self.approve_all()
        writes = len(Handler.writes)
        pipeline.run(self.store, self.crm)
        self.assertEqual(self.pending(), [])
        self.assertEqual(len(Handler.writes), writes)

    def test_rejected_stays_rejected(self):
        key = self.of("LIM")["key"]
        apply.reject(self.store, key)
        pipeline.run(self.store, self.crm)
        self.assertNotIn(key, [p["key"] for p in self.pending()])
        self.assertEqual(Handler.writes, [])

    def test_retry_does_not_create_twice(self):
        key = self.of("TIF")["key"]
        Handler.fail_patch = True
        apply.approve(self.store, self.crm, key)
        self.assertEqual(self.store.get(key)["status"], "failed")
        pipeline.run(self.store, self.crm)
        Handler.fail_patch = False
        apply.approve(self.store, self.crm, key)
        apply.approve(self.store, self.crm, key)
        self.assertEqual(self.store.get(key)["status"], "applied")
        self.assertEqual(sum(w[0] == "POST" for w in Handler.writes), 1)

    def test_billing_rule_is_rechecked_when_approving(self):
        key = self.of("LIM")["key"]
        Handler.db["LIM"]["outstanding_ar"] = 10
        apply.approve(self.store, self.crm, key)
        self.assertEqual(self.store.get(key)["status"], "failed")
        self.assertEqual(Handler.db["LIM"]["parent_id"], "HARB")

    def test_incomplete_scrape_stops(self):
        Handler.listed = 12
        with self.assertRaises(RuntimeError):
            pipeline.run(self.store, self.crm)

    def test_normalizing(self):
        self.assertEqual(norm_street("1250 Northwest Franklin St."), norm_street("1250 NW Franklin Street"))
        for a, b in [("Bellhaven Rehab and Nursing of Grove City", "Bellhaven Rehabilitation & Nursing of Grove City"),
                     ("Bellhaven Health Care Center of Ashland", "Bellhaven Healthcare Centre of Ashland"),
                     ("Arbors at Bellhaven Dayton", "The Arbors at Bellhaven - Dayton"),
                     ("Bellhaven of Sycamore Ridge", "Bellhaven at Sycamore Ridge")]:
            self.assertEqual(norm_name(a), norm_name(b))


class AccountIdTest(SyncTest):
    """The same tests against a CRM that calls the field account_id."""
    def setUp(self):
        Handler.id_key = "account_id"
        self.addCleanup(setattr, Handler, "id_key", "id")
        super().setUp()


if __name__ == "__main__":
    unittest.main()
