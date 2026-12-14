"""Bill-splitting API, Python stdlib only.

Tenancy rule: a request names its group with the X-Group-Key header, and every query is scoped
to that group's id. A key for another group gets 404, so ids of other groups are not revealed.

Run: python3 app.py [--port 8000] [--db demo.db]
"""
import argparse
import json
import os
import re
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import db as dbmod
from split import SplitError, balances, split_even

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "index.html")
BILLS = re.compile(r"^/api/groups/(\d+)/bills$")
BALANCES = re.compile(r"^/api/groups/(\d+)/balances$")
GROUP = re.compile(r"^/api/groups/(\d+)$")


class HttpError(Exception):
    def __init__(self, status, message):
        Exception.__init__(self, message)
        self.status = status


class App:
    def __init__(self, path):
        self.db = dbmod.connect(path)

    def close(self):
        self.db.close()

    def handle(self, method, path, headers, raw):
        """Return (status, payload). payload is a dict, or bytes for the HTML page."""
        try:
            return self._route(method, path, headers, raw)
        except HttpError as exc:
            return exc.status, {"error": str(exc)}
        except SplitError as exc:
            return 400, {"error": str(exc)}

    def _route(self, method, path, headers, raw):
        if method == "GET" and path in ("/", "/index.html"):
            with open(PAGE, "rb") as fh:
                return 200, fh.read()
        if method == "POST" and path == "/api/groups":
            return 201, self.create_group(_json(raw))
        for pattern, verb, fn in (
            (GROUP, "GET", self.get_group),
            (BILLS, "POST", self.add_bill),
            (BALANCES, "GET", self.get_balances),
        ):
            m = pattern.match(path)
            if m and method == verb:
                group_id = self._tenant(headers, int(m.group(1)))
                if verb == "POST":
                    return 201, fn(group_id, _json(raw))
                return 200, fn(group_id)
        raise HttpError(404, "not found")

    def _tenant(self, headers, group_id):
        key = headers.get("X-Group-Key") or headers.get("x-group-key")
        if not key:
            raise HttpError(401, "X-Group-Key header required")
        row = self.db.execute("SELECT id FROM groups WHERE key = ?", (key,)).fetchone()
        if row is None or row[0] != group_id:
            raise HttpError(404, "not found")
        return group_id

    def _members(self, group_id):
        rows = self.db.execute(
            "SELECT id, name FROM members WHERE group_id = ? ORDER BY id", (group_id,)).fetchall()
        return [{"id": r[0], "name": r[1]} for r in rows]

    def create_group(self, body):
        name = str(body.get("name", "")).strip()
        members = body.get("members") or []
        if not name or not isinstance(members, list) or not members:
            raise HttpError(400, "name and a non-empty members list are required")
        key = secrets.token_urlsafe(16)
        with self.db:
            cur = self.db.execute("INSERT INTO groups (name, key) VALUES (?, ?)", (name, key))
            gid = cur.lastrowid
            for member in members:
                self.db.execute("INSERT INTO members (group_id, name) VALUES (?, ?)", (gid, str(member)))
        return {"id": gid, "name": name, "key": key, "members": self._members(gid)}

    def get_group(self, group_id):
        name = self.db.execute("SELECT name FROM groups WHERE id = ?", (group_id,)).fetchone()[0]
        return {"id": group_id, "name": name, "members": self._members(group_id)}

    def add_bill(self, group_id, body):
        member_ids = [m["id"] for m in self._members(group_id)]
        payer = body.get("payer_id")
        if payer not in member_ids:
            raise HttpError(404, "payer not found in this group")
        shares = split_even(body.get("total_cents"), member_ids)
        with self.db:
            cur = self.db.execute(
                "INSERT INTO bills (group_id, payer_id, description, total_cents) VALUES (?, ?, ?, ?)",
                (group_id, payer, str(body.get("description", "")), body["total_cents"]))
            for mid, cents in shares.items():
                self.db.execute(
                    "INSERT INTO shares (bill_id, member_id, cents) VALUES (?, ?, ?)",
                    (cur.lastrowid, mid, cents))
        return {"id": cur.lastrowid, "payer_id": payer, "total_cents": body["total_cents"],
                "shares": {str(k): v for k, v in shares.items()}}

    def get_balances(self, group_id):
        member_ids = [m["id"] for m in self._members(group_id)]
        bills = []
        for bill_id, payer in self.db.execute(
                "SELECT id, payer_id FROM bills WHERE group_id = ? ORDER BY id", (group_id,)):
            shares = dict(self.db.execute(
                "SELECT member_id, cents FROM shares WHERE bill_id = ?", (bill_id,)).fetchall())
            bills.append({"payer_id": payer, "shares": shares})
        return {"balances": {str(k): v for k, v in balances(bills, member_ids).items()}}


def _json(raw):
    try:
        body = json.loads(raw.decode() or "{}")
    except ValueError:
        raise HttpError(400, "body must be JSON")
    if not isinstance(body, dict):
        raise HttpError(400, "body must be a JSON object")
    return body


def make_server(db_path, port=8000, host="127.0.0.1"):
    app = App(db_path)

    class Handler(BaseHTTPRequestHandler):
        def _serve(self, method):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            status, payload = app.handle(method, self.path, dict(self.headers.items()), raw)
            if isinstance(payload, bytes):
                body, ctype = payload, "text/html; charset=utf-8"
            else:
                body, ctype = json.dumps(payload).encode(), "application/json"
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self._serve("GET")

        def do_POST(self):
            self._serve("POST")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    server.app = app
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", default="demo.db")
    args = parser.parse_args()
    srv = make_server(args.db, args.port)
    print("serving on http://127.0.0.1:%d" % args.port)
    srv.serve_forever()
