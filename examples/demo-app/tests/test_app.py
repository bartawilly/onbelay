import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from app import App, make_server


class AppTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.app = App(os.path.join(self.tmp, "t.db"))

    def tearDown(self):
        self.app.close()
        shutil.rmtree(self.tmp)

    def call(self, method, path, body=None, key=None):
        headers = {"X-Group-Key": key} if key else {}
        raw = json.dumps(body).encode() if body is not None else b""
        status, payload = self.app.handle(method, path, headers, raw)
        return status, payload

    def make_group(self, name="Flat 4", members=("Ana", "Ben", "Cy")):
        status, group = self.call("POST", "/api/groups", {"name": name, "members": list(members)})
        self.assertEqual(status, 201)
        return group

    def test_create_group_returns_key_and_members(self):
        group = self.make_group()
        self.assertEqual([m["name"] for m in group["members"]], ["Ana", "Ben", "Cy"])
        self.assertTrue(group["key"])

    def test_bill_is_split_in_cents_and_balances_net_to_zero(self):
        g = self.make_group()
        ana = g["members"][0]["id"]
        status, bill = self.call(
            "POST", "/api/groups/%d/bills" % g["id"],
            {"payer_id": ana, "description": "groceries", "total_cents": 1000}, g["key"])
        self.assertEqual(status, 201)
        self.assertEqual(sorted(bill["shares"].values()), [333, 333, 334])
        status, bal = self.call("GET", "/api/groups/%d/balances" % g["id"], key=g["key"])
        self.assertEqual(status, 200)
        self.assertEqual(sum(bal["balances"].values()), 0)
        self.assertEqual(bal["balances"][str(ana)], 666)

    def test_float_amount_is_rejected(self):
        g = self.make_group()
        status, err = self.call(
            "POST", "/api/groups/%d/bills" % g["id"],
            {"payer_id": g["members"][0]["id"], "description": "x", "total_cents": 9.99}, g["key"])
        self.assertEqual(status, 400)
        self.assertIn("integer", err["error"])

    def test_missing_key_is_refused(self):
        g = self.make_group()
        status, _ = self.call("GET", "/api/groups/%d/balances" % g["id"])
        self.assertEqual(status, 401)

    def test_one_groups_key_cannot_read_another_group(self):
        a = self.make_group("A")
        b = self.make_group("B")
        status, _ = self.call("GET", "/api/groups/%d/balances" % b["id"], key=a["key"])
        self.assertEqual(status, 404)

    def test_payer_from_another_group_is_refused(self):
        a = self.make_group("A")
        b = self.make_group("B")
        status, _ = self.call(
            "POST", "/api/groups/%d/bills" % a["id"],
            {"payer_id": b["members"][0]["id"], "description": "x", "total_cents": 100}, a["key"])
        self.assertEqual(status, 404)

    def test_migration_is_recorded_once(self):
        self.app.close()
        self.app = App(os.path.join(self.tmp, "t.db"))
        rows = self.app.db.execute("SELECT version FROM schema_migrations").fetchall()
        self.assertEqual([r[0] for r in rows], ["001_init.sql"])


class HttpSmokeTest(unittest.TestCase):
    def test_page_and_api_over_http(self):
        tmp = tempfile.mkdtemp()
        server = make_server(os.path.join(tmp, "t.db"), port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:%d" % server.server_address[1]
        try:
            with urllib.request.urlopen(base + "/") as r:
                self.assertIn(b"<html", r.read())
            req = urllib.request.Request(
                base + "/api/groups", data=json.dumps({"name": "n", "members": ["x"]}).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req) as r:
                self.assertEqual(r.status, 201)
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(base + "/api/groups/1/balances")
            self.assertEqual(ctx.exception.code, 401)
        finally:
            server.shutdown()
            server.server_close()
            server.app.close()
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
