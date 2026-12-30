"""Run with python examples/client.py while server.py is running."""
from http.client import HTTPConnection
from pathlib import Path
import json


def call(path, data=None, key=None):
    con = HTTPConnection("127.0.0.1", 18787, timeout=5)
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Idempotency-Key"] = key
    try:
        con.request("GET" if data is None else "POST", "/v1/" + path,
                    None if data is None else json.dumps(data), headers)
        res = con.getresponse()
        doc = json.load(res)
        if res.status >= 400:
            raise RuntimeError(doc)
        return doc
    finally:
        con.close()


if __name__ == "__main__":
    batch = json.loads(Path(__file__).with_name("batch.json").read_text(encoding="utf-8"))
    print("Quote", call("quote", {"units": 10000, "channels": 100}))
    for item in batch:
        call("jobs/validate", item["body"])
    jobs = [call("jobs", item["body"], item["key"]) for item in batch]
    for job, outcome in zip(jobs, ("published", "failed", "uncertain")):
        path = "jobs/" + job["id"]
        if job["status"] == "scheduled":
            call(path + "/simulate", {"status": outcome})
        print(job["channel_id"], call(path)["status"])
    print("Partial", call("balance"))
    last = "jobs/" + jobs[-1]["id"]
    if call(last)["status"] == "uncertain":
        call(last + "/simulate", {"status": "published"})
    print("Final", call("balance"))
