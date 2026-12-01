"""chat.py: toy chat server for Banake Dekha 2/5 (TICK). Standard library only (Python 3.9).

Not how any real chat app works inside; a small version to see the three message states.

State of a message: sent -> delivered -> read.
  POST /send   {"from","to","text","client_id"}  store the message (state "sent"). First tick.
               client_id makes a retry safe: the same (from, client_id) again returns the same message, no new row.
  GET  /inbox?user=bob                           hand over every waiting message, in order, mark it "delivered". Second tick.
  POST /read   {"user","ids":[...]}              mark delivered messages "read". Blue.
  GET  /status?id=N                              state and the three server times.

QUEUE=False is the "no line" version: the server keeps a message only if the receiver was seen in the last
ONLINE_WINDOW seconds; otherwise it is dropped and never delivered.
Times are server-side seconds since the demo started (clock passed in by demo.py), rounded to 0.01.
"""
import json
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

SCHEMA = """
CREATE TABLE messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  sender TEXT, receiver TEXT, text TEXT, client_id TEXT,
  state TEXT, t_sent REAL, t_delivered REAL, t_read REAL,
  UNIQUE (sender, client_id)
);
"""


class ChatServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, db_path, clock, queue=True, online_window=1.0):
        self.db_path, self.clock, self.queue, self.online_window = db_path, clock, queue, online_window
        self.last_seen = {}            # user -> server time of the last /inbox call
        self.lock = threading.Lock()   # one writer at a time (SQLite file)
        self.counts = {"send": 0, "send_duplicate": 0, "send_dropped": 0, "inbox": 0, "read": 0, "status": 0}
        con = sqlite3.connect(db_path)
        con.executescript(SCHEMA)
        con.close()
        super().__init__(("127.0.0.1", port), Handler)

    def now(self):
        return round(self.clock(), 2)

    def db(self):
        con = sqlite3.connect(self.db_path, timeout=10, isolation_level=None)
        con.row_factory = sqlite3.Row
        return con


def row_dict(r):
    return {k: r[k] for k in ("id", "sender", "receiver", "text", "state", "t_sent", "t_delivered", "t_read")}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def do_POST(self):
        s = self.server
        path = urlparse(self.path).path
        if path == "/send":
            b = self.body()
            with s.lock:
                s.counts["send"] += 1
                now = s.now()
                if not s.queue:
                    seen = s.last_seen.get(b["to"])
                    if seen is None or now - seen > s.online_window:
                        s.counts["send_dropped"] += 1
                        return self.reply(200, {"id": None, "stored": False, "t": now})
                con = s.db()
                try:
                    cur = con.execute("INSERT INTO messages (sender, receiver, text, client_id, state, t_sent) "
                                      "VALUES (?, ?, ?, ?, 'sent', ?)", (b["from"], b["to"], b["text"], b.get("client_id"), now))
                    return self.reply(200, {"id": cur.lastrowid, "stored": True, "duplicate": False, "t": now})
                except sqlite3.IntegrityError:
                    # same sender + same client_id: a retry. Give back the message we already have.
                    s.counts["send_duplicate"] += 1
                    r = con.execute("SELECT id, t_sent FROM messages WHERE sender = ? AND client_id = ?",
                                    (b["from"], b["client_id"])).fetchone()
                    return self.reply(200, {"id": r["id"], "stored": True, "duplicate": True, "t": r["t_sent"]})
                finally:
                    con.close()
        if path == "/read":
            b = self.body()
            with s.lock:
                s.counts["read"] += 1
                now, con = s.now(), s.db()
                changed = []
                for i in b["ids"]:
                    c = con.execute("UPDATE messages SET state = 'read', t_read = ? "
                                    "WHERE id = ? AND receiver = ? AND state = 'delivered'", (now, i, b["user"]))
                    if c.rowcount:
                        changed.append(i)
                con.close()
            return self.reply(200, {"read": changed, "t": now})
        self.reply(404, {"error": "not found"})

    def do_GET(self):
        s = self.server
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/inbox":
            with s.lock:
                s.counts["inbox"] += 1
                now, con = s.now(), s.db()
                s.last_seen[q["user"]] = now
                con.execute("BEGIN IMMEDIATE")
                rows = con.execute("SELECT * FROM messages WHERE receiver = ? AND state = 'sent' ORDER BY id",
                                   (q["user"],)).fetchall()
                con.executemany("UPDATE messages SET state = 'delivered', t_delivered = ? WHERE id = ?",
                                [(now, r["id"]) for r in rows])
                con.execute("COMMIT")
                con.close()
            return self.reply(200, {"messages": [dict(row_dict(r), state="delivered", t_delivered=now) for r in rows], "t": now})
        if u.path == "/status":
            s.counts["status"] += 1
            con = s.db()
            r = con.execute("SELECT * FROM messages WHERE id = ?", (int(q["id"]),)).fetchone()
            con.close()
            return self.reply(200, row_dict(r) if r else {"error": "no such message"})
        if u.path == "/rows":
            con = s.db()
            n = con.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            con.close()
            return self.reply(200, {"rows": n})
        self.reply(404, {"error": "not found"})


def start(port, db_path, clock, queue=True, online_window=1.0):
    srv = ChatServer(port, db_path, clock, queue=queue, online_window=online_window)
    th = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    th.start()
    return srv
