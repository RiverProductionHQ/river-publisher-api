"""In-memory fictional projects for the River Publisher integration demo."""
from datetime import datetime
import json
from pathlib import Path
import re
from threading import RLock
import uuid

PLANS = json.loads(Path(__file__).with_name("plans.json").read_text(encoding="utf-8"))
POSTS = ("tg-news", "tg-city", "vk-news", "max-news")
ARTICLES = ("telegraph-news", "blogger-news", "wp-news", "ghost-news", "forem-news")
CHANNELS = POSTS + ARTICLES
HELD = {"scheduled", "uncertain"}
NEXT = {"scheduled": {"published", "cancelled", "failed", "uncertain"},
        "uncertain": {"published", "failed", "unresolved"}}


class Problem(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code
        super().__init__(code)


def require(ok, code="invalid_request", status=400):
    if not ok:
        raise Problem(status, code)


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value)


def quote(data):
    if set(data) in ({"units"}, {"units", "channels"}):
        # The optional v0.1 channel count no longer affects price.
        require("channels" not in data or (type(data["channels"]) is int and data["channels"] >= 0),
                "invalid_volume")
        units = data["units"]
    else:
        require(set(data) == {"posts", "articles"} and
                all(type(n) is int and n >= 0 for n in data.values()), "invalid_volume")
        units = data["posts"] + data["articles"]
    require(type(units) is int and 0 < units <= 10**9, "invalid_volume")
    options = []
    for plan in PLANS["plans"]:
        extra = max(0, (units - plan["units"] + 999) // 1000)
        if extra <= plan["max_blocks"]:
            options.append(dict(plan=plan["id"], quota=plan["units"] + extra * 1000,
                                blocks=extra, rub=plan["price"] + plan["per_extra_1000"] * extra))
    if not options:
        return {"status": "custom"}
    return dict(status="estimate", **min(options, key=lambda x: x["rub"]))


def validate(body, channels):
    kind = body.get("kind", "post")
    require(kind in ("post", "article"), "invalid_kind")
    article = kind == "article"
    common = {"channel_id", "content", "publish_at"}
    if article:
        require(set(body) == common | {"kind", "title"}, "invalid_article")
        title = body["title"]
        require(isinstance(title, str) and title.strip() and len(title) <= 200, "invalid_title")
    else:
        require(common <= set(body) <= common | {"kind", "asset_ref"})
    channel = body["channel_id"]
    require(isinstance(channel, str) and channel in channels, "channel_not_granted", 403)
    require(channel in (ARTICLES if article else POSTS), "wrong_destination")
    text = body["content"]
    require(isinstance(text, str) and text.strip() and len(text) <= (10000 if article else 1000), "invalid_text")
    when = body["publish_at"]
    require(matches(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", when), "invalid_time")
    try:
        datetime.fromisoformat(when)
    except ValueError:
        raise Problem(400, "invalid_time") from None
    if "asset_ref" in body:
        require(channel.startswith("tg-") and matches(r"[a-zA-Z0-9_-]{1,60}_v[1-9][0-9]{0,5}",
                                                     body["asset_ref"]), "invalid_asset")


class Project:
    def __init__(self, units=3, channels=CHANNELS):
        self.lock = RLock()
        self.units = units
        self.channels = frozenset(channels)
        self.keys, self.jobs = {}, {}
        self.charged = self.held = 0

    def balance(self):
        with self.lock:
            return dict(charged=self.charged, held=self.held,
                        available=self.units - self.charged - self.held)

    def create(self, key, body):
        require(matches(r"[a-zA-Z0-9._-]{1,96}", key), "invalid_key")
        validate(body, self.channels)
        with self.lock:
            if key in self.keys:
                previous, job_id = self.keys[key]
                require(previous == body, "key_conflict", 409)
                return 200, self.read(job_id)
            require(self.balance()["available"] > 0, "no_units", 409)
            require(len(self.jobs) < 10000, "restart_demo", 409)
            job_id = uuid.uuid4().hex
            self.keys[key] = (body.copy(), job_id)
            self.jobs[job_id] = dict(id=job_id, status="scheduled", channel_id=body["channel_id"],
                                     revision=1, kind=body.get("kind", "post"), receipt=None)
            self.held += 1
            return 201, self.read(job_id)

    def read(self, job_id):
        with self.lock:
            require(job_id in self.jobs, "unknown_job", 404)
            return self.jobs[job_id].copy()

    def change(self, job_id, status):
        with self.lock:
            job = self.read(job_id)
            old = job["status"]
            if status == old:
                return job
            require(status in NEXT.get(old, ()), "state_conflict", 409)
            self.held += int(status in HELD) - int(old in HELD)
            if status == "published":
                self.charged += 1
                job["receipt"] = "mock-" + job_id
            job.update(status=status, revision=job["revision"] + 1)
            self.jobs[job_id] = job
            return job.copy()
