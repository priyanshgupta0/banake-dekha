"""wallet.py: a toy wallet server for one demo. Not a payment system: no real money, no users, no security.

POST /pay  body {"from": "alice", "to": "shop", "amount": 300}
  optional header Idempotency-Key: <key>
  - with a key: the key is looked up inside one write transaction (BEGIN IMMEDIATE).
      seen before, same body  -> the saved status and body are sent again, header X-Replayed: true, no money moves
      seen before, other body -> 422, no money moves
      new                     -> debit, credit, ledger row, saved answer, COMMIT
  - without a key: debit, credit, ledger row, COMMIT (no lookup)
After a real execution (not a replay) the reply waits REPLY_DELAY seconds: a slow reply after the money already moved.
"""
import hashlib
import json
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPLY_DELAY = 1.5

SCHEMA = """
CREATE TABLE accounts(name TEXT PRIMARY KEY, balance INTEGER);
CREATE TABLE ledger(id INTEGER PRIMARY KEY AUTOINCREMENT, from_name TEXT, to_name TEXT, amount INTEGER, idem_key TEXT);
CREATE TABLE idempotency(key TEXT PRIMARY KEY, body_hash TEXT, status INTEGER, response TEXT);
"""


def init_db(path, start_balance):
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO accounts VALUES (?, ?)", [("alice", start_balance), ("shop", 0)])
    con.commit()
    con.close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, body, replayed=None):
        data = body.encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            if replayed is not None:
                self.send_header("X-Replayed", "true" if replayed else "false")
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the client already gave up (timed out); the money has moved anyway

    def do_POST(self):
        srv = self.server
        with srv.count_lock:
            srv.requests += 1
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        req = json.loads(raw)
        key = self.headers.get("Idempotency-Key")
        con = sqlite3.connect(srv.db_path, timeout=10, isolation_level=None)
        try:
            con.execute("BEGIN IMMEDIATE")
            if key is not None:
                row = con.execute("SELECT body_hash, status, response FROM idempotency WHERE key = ?", (key,)).fetchone()
                if row is not None:
                    con.execute("ROLLBACK")
                    if row[0] != hashlib.sha256(raw).hexdigest():
                        return self.send(422, json.dumps({"error": "same key, different request"}))
                    return self.send(row[1], row[2], replayed=True)
            amt = int(req["amount"])
            con.execute("UPDATE accounts SET balance = balance - ? WHERE name = ?", (amt, req["from"]))
            con.execute("UPDATE accounts SET balance = balance + ? WHERE name = ?", (amt, req["to"]))
            cur = con.execute("INSERT INTO ledger(from_name, to_name, amount, idem_key) VALUES (?, ?, ?, ?)",
                              (req["from"], req["to"], amt, key))
            bal = con.execute("SELECT balance FROM accounts WHERE name = ?", (req["from"],)).fetchone()[0]
            body = json.dumps({"status": "paid", "ledger_id": cur.lastrowid, "balance": bal})
            if key is not None:
                con.execute("INSERT INTO idempotency VALUES (?, ?, ?, ?)", (key, hashlib.sha256(raw).hexdigest(), 200, body))
            con.execute("COMMIT")
        finally:
            con.close()
        time.sleep(REPLY_DELAY)
        self.send(200, body, replayed=False if key is not None else None)


def make_server(port, db_path):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.db_path = db_path
    srv.requests = 0
    srv.count_lock = threading.Lock()
    return srv
