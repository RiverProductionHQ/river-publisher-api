from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
from pathlib import Path
import threading
import unittest

from server import Sandbox

SAMPLE = json.loads((Path(__file__).parent / "examples/batch.json").read_text(encoding="utf-8"))[0]["body"]


class APITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Sandbox(0)
        threading.Thread(target=cls.app.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()
        cls.app.server_close()

    def setUp(self):
        from ledger import Project
        self.app.projects["alpha"] = Project()

    def call(self, path, body=None, key=None, project="alpha", headers=None):
        c = HTTPConnection("127.0.0.1", self.app.server_port, timeout=6)
        h = {"X-Demo-Project": project, "Content-Type": "application/json", **(headers or {})}
        if key is not None:
            h["Idempotency-Key"] = key
        raw = body if isinstance(body, bytes) or body is None else json.dumps(body)
        try:
            c.request("GET" if body is None else "POST", "/v1/" + path, raw, h)
            r = c.getresponse()
            return r.status, json.load(r)
        finally:
            c.close()

    def create(self):
        status, doc = self.call("jobs", SAMPLE, "one")
        self.assertEqual(status, 201)
        return "jobs/" + doc["id"]

    def balance(self, charged, held):
        self.assertEqual(self.call("balance"), (200, dict(charged=charged, held=held,
                                                        available=3-held-charged)))

    def test_quota_race(self):
        with ThreadPoolExecutor(8) as pool:
            codes = list(pool.map(lambda i: self.call("jobs", SAMPLE, str(i))[0], range(25)))
        self.assertEqual(sorted(codes), [201]*3 + [409]*22)
        self.balance(0, 3)

    def test_duplicate_race(self):
        with ThreadPoolExecutor(8) as pool:
            replies = list(pool.map(lambda _: self.call("jobs", SAMPLE, "same"), range(24)))
        self.assertEqual(sorted(x[0] for x in replies), [200]*23 + [201])
        self.assertEqual(len({x[1]["id"] for x in replies}), 1)
        self.balance(0, 1)

    def test_key(self):
        self.assertEqual(self.call("jobs", SAMPLE)[0], 400)
        self.create()
        self.assertEqual(self.call("jobs", dict(SAMPLE, content="Other"), "one")[0], 409)
        self.balance(0, 1)

    def test_cancel(self):
        path = self.create()
        a = self.call(path+"/cancel", {})
        self.assertEqual(a[1]["status"], "cancelled")
        self.assertEqual(a, self.call(path+"/cancel", {}))
        self.assertEqual(a, self.call("jobs", SAMPLE, "one"))
        self.assertEqual(self.call(path+"/simulate", {"status": "published"})[0], 409)
        self.balance(0, 0)

    def test_reconcile(self):
        path = self.create()
        simulate = path+"/simulate"
        self.assertEqual(self.call(simulate, {"status": "uncertain"})[0], 200)
        self.balance(0, 1)
        self.assertEqual(self.call(path+"/cancel", {})[0], 409)
        res = self.call(simulate, {"status": "published"})
        self.assertTrue(res[1]["receipt"].startswith("mock-"))
        self.assertEqual(res[1]["revision"], 3)
        self.assertEqual(res, self.call(simulate, {"status": "published"}))
        self.assertEqual(res, self.call(path))
        self.assertEqual(self.call(simulate, {"status": "failed"})[0], 409)
        self.balance(1, 0)

    def test_timeout(self):
        path = self.create()+"/simulate"
        self.assertEqual(self.call(path, {"status": "unresolved"})[0], 409)
        for status in ("uncertain", "unresolved"):
            self.assertEqual(self.call(path, {"status": status})[0], 200)
        self.assertEqual(self.call(path, {"status": "published"})[0], 409)
        self.balance(0, 0)

    def test_failure(self):
        self.assertEqual(self.call(self.create()+"/simulate", {"status": "failed"})[0], 200)
        self.balance(0, 0)

    def test_scope(self):
        path = self.create()
        self.assertEqual(self.call(path, project="beta")[0], 404)
        self.assertEqual(self.call(path+"/cancel", {}, project="beta")[0], 404)
        self.assertEqual(self.call("jobs", SAMPLE, "one", "beta")[0], 201)
        self.assertEqual(self.call("jobs", dict(SAMPLE, channel_id="tg-city"), "b", "beta")[0], 403)
        self.assertEqual(self.call("balance", project="unknown")[0], 403)

    def test_validate(self):
        self.assertEqual(self.call("jobs/validate", SAMPLE), (200, {"valid": True}))
        for changes in ({"asset_ref": "https://example.invalid"}, {"access": "x"},
                        {"channel_id": "vk-news"}, {"content": " "}, {"publish_at": "2030-02-31T12:00:00Z"}):
            self.assertEqual(self.call("jobs/validate", dict(SAMPLE, **changes))[0], 400)
        self.balance(0, 0)

    def test_request(self):
        for h in ({"Origin": "https://example.invalid"}, {"Host": "example.invalid"},
                  {"Authorization": "demo"}):
            self.assertEqual(self.call("balance", headers=h)[0], 403)
        for data in (b"{", b'{"a":1,"a":2}', b'[]', b'"\xff"'):
            self.assertEqual(self.call("jobs", data)[0], 400)
        self.assertEqual(self.call("jobs", b"x"*16385)[0], 413)
        self.assertEqual(self.call("jobs", {}, headers={"Content-Type": "text/plain"})[0], 415)

    def test_quote(self):
        for n, channels, rub in [(1, 1, 1990), (1001, 25, 3480), (6000, 25, 9440),
                                 (6001, 25, 11900), (1000, 26, 11900), (10000, 200, 11900),
                                 (10001, 200, 12890), (33000, 200, 34670), (33001, 100, 34900),
                                 (50000, 1000, 34900), (2000, 201, 34900),
                                 (50001, 100, None), (10000, 1001, None)]:
            code, doc = self.call("quote", dict(units=n, channels=channels))
            self.assertEqual(code, 200)
            self.assertEqual(doc.get("rub"), rub)
        for n in (False, 0, -1, 1.1, "10"):
            self.assertEqual(self.call("quote", dict(units=n, channels=1))[0], 400)


if __name__ == "__main__":
    unittest.main()
