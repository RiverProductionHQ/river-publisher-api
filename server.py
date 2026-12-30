"""Loopback-only HTTP sandbox. Use fictional data. No production transport."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from threading import BoundedSemaphore
from ledger import Project, Problem, quote, require, validate

SIMULATED = ("published", "failed", "uncertain", "unresolved")


def unique(pairs):
    require(len(pairs) == len(dict(pairs)), "duplicate_field")
    return dict(pairs)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(4)

    def header(self, name, default=None):
        values = self.headers.get_all(name, [])
        require(len(values) <= 1, "duplicate_header")
        return values[0] if values else default

    def payload(self):
        require(not self.header("Transfer-Encoding"), "invalid_encoding")
        require(self.headers.get_content_type() == "application/json", "expected_json", 415)
        length = self.header("Content-Length")
        require(length and re.fullmatch("[0-9]{1,6}", length), "invalid_length")
        require(0 < int(length) <= 16384, "body_size", 413)
        try:
            body = json.loads(self.rfile.read(int(length)).decode("utf-8"), object_pairs_hook=unique)
            require(type(body) is dict)
            json.dumps(body, ensure_ascii=False).encode("utf-8")
        except (ValueError, RecursionError):
            raise Problem(400, "invalid_json") from None
        return body

    def dispatch(self):
        port = self.server.server_port
        require(self.header("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")
                and self.header("Origin") in (None, f"http://127.0.0.1:{port}", f"http://localhost:{port}"),
                "local_only", 403)
        require(not self.header("Authorization"), "no_credentials", 403)
        project = self.server.projects.get(self.header("X-Demo-Project", "alpha"))
        require(project, "unknown_project", 403)
        path = self.path
        if self.command == "GET":
            if path == "/v1/balance":
                return 200, project.balance()
            match = re.fullmatch(r"/v1/jobs/([a-f0-9]{32})", path)
            require(match, "unknown_path", 404)
            return 200, project.read(match[1])
        data = self.payload()
        if path == "/v1/quote":
            return 200, quote(data)
        if path == "/v1/jobs/validate":
            validate(data, project.channels)
            return 200, {"valid": True}
        if path == "/v1/jobs":
            return project.create(self.header("Idempotency-Key"), data)
        match = re.fullmatch(r"/v1/jobs/([a-f0-9]{32})/(simulate|cancel)", path)
        require(match, "unknown_path", 404)
        status = "cancelled"
        if match[2] == "simulate":
            require(set(data) == {"status"} and data["status"] in SIMULATED, "invalid_status")
            status = data["status"]
        else:
            require(data == {})
        return 200, project.change(match[1], status)

    def handle_api(self):
        self.close_connection = True
        try:
            status, data = self.dispatch()
        except Problem as ex:
            status, data = ex.status, {"error": ex.code}
        out = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST = handle_api


class Sandbox(ThreadingHTTPServer):
    allow_reuse_address = False
    request_queue_size = 32

    def __init__(self, port=18787):
        self.projects = {"alpha": Project(), "beta": Project(channels=("tg-news",))}
        self.slots = BoundedSemaphore(16)
        super().__init__(("127.0.0.1", port), Handler)

    def process_request(self, *args):
        self.slots.acquire()
        super().process_request(*args)

    def process_request_thread(self, *args):
        try:
            super().process_request_thread(*args)
        finally:
            self.slots.release()


if __name__ == "__main__":
    with Sandbox() as server:
        print("River Publisher sandbox · http://127.0.0.1:18787/v1/balance · Ctrl+C to stop", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
