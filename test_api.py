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
                                 (6001, 25, 11900), (1000, 26, 1990), (10000, 200, 11900),
                                 (10001, 200, 12890), (33000, 200, 34670), (33001, 100, 34900),
                                 (50000, 1000, 34900), (2000, 201, 3480),
                                 (50001, 100, None), (10000, 1001, 11900)]:
            code, doc = self.call("quote", dict(units=n, channels=channels))
            self.assertEqual(code, 200)
            self.assertEqual(doc.get("rub"), rub)
        for n in (False, 0, -1, 1.1, "10"):
            self.assertEqual(self.call("quote", dict(units=n, channels=1))[0], 400)


    def test_pool(self):
        for posts, articles, price in [(0, 1000, 1990), (999, 1, 1990), (0, 1001, 3480),
                                       (6001, 0, 11900), (8000, 2000, 11900),
                                       (12000, 21001, 34900), (50, 50000, None)]:
            status, quote = self.call("quote", dict(posts=posts, articles=articles))
            self.assertEqual(status, 200)
            self.assertEqual(quote.get("rub"), price)
        plain = self.call("quote", {"units": 1000})
        self.assertEqual(plain[1]["rub"], 1990)
        for channels in [0, 1, 25, 201, 999999]:
            self.assertEqual(plain, self.call("quote", dict(units=1000, channels=channels)))
        for data in [dict(posts=1, articles=-1), dict(posts=0, articles=0),
                     dict(posts=True, articles=5), dict(posts=1, articles=1, units=2),
                     dict(units=10, channels="3"), dict(posts=10**9, articles=1)]:
            self.assertEqual(self.call("quote", data)[0], 400)

    def test_shared_quota(self):
        post = self.create()
        article = dict(kind="article", channel_id="blogger-news", title="Edition",
                       content="Body", publish_at=SAMPLE["publish_at"])
        first = self.call("jobs", article, "story")
        self.assertEqual(first[0], 201)
        self.assertEqual(first[1]["kind"], "article")
        self.assertEqual(self.call("jobs", article, "story"), (200, first[1]))
        self.assertEqual(self.call("jobs", dict(article, title="Changed"), "story")[0], 409)
        other = self.call("jobs", dict(article, channel_id="wp-news"), "story-wp")
        self.assertEqual(other[0], 201)
        self.balance(0, 3)
        self.assertEqual(self.call("jobs", SAMPLE, "more")[0], 409)
        for job in [post, "jobs/"+first[1]["id"]]:
            self.assertEqual(self.call(job+"/simulate", {"status": "published"})[0], 200)
        self.call("jobs/"+other[1]["id"]+"/simulate", {"status": "failed"})
        self.balance(2, 0)

    def test_article_validation(self):
        from ledger import ARTICLES
        data = dict(kind="article", title="Issue", channel_id="telegraph-news",
                    content="a"*2000, publish_at=SAMPLE["publish_at"])
        for name in ARTICLES:
            self.assertEqual(self.call("jobs/validate", dict(data, channel_id=name))[0], 200)
        for edits in [dict(title=" "), dict(kind="post"), dict(kind="unknown"),
                      dict(channel_id="vk-news"), dict(content="x"*10001), dict(asset_ref="file_v1")]:
            self.assertEqual(self.call("jobs/validate", dict(data, **edits))[0], 400)
        self.assertEqual(self.call("jobs/validate", data, project="beta")[0], 403)
        self.balance(0, 0)

if __name__ == "__main__":
    unittest.main()
