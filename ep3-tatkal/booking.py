"""booking.py: toy seat-booking server for Banake Dekha 3/5 (TATKAL). Python 3.9+, standard library only.

One table holds how many seats are left; POST /book tries to take one. Three modes:
  nolock  read "left", pause 2 ms (stands in for real work), write left-1, insert a booking. No lock.
  lock    the same code inside one threading.Lock(). This is the only difference.
  gate    lock + a waiting-room limit: at most MAX_INSIDE requests inside at once; the rest get
          429 Too Many Requests with Retry-After: 1 (RFC 6585) and never touch the database.

Toy version on one machine: localhost only, no real users, no money, no security.
Not how IRCTC or any other site is built; we do not know how they built theirs.
usage (own terminal, optional): python3 booking.py --mode lock --port 8703   (GET /health answers "ok")
"""
import argparse
import json
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAUSE = 0.002


def init_db(path, seats):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE seats(id INTEGER PRIMARY KEY CHECK(id=1), left INTEGER)")
    db.execute("CREATE TABLE bookings(id INTEGER PRIMARY KEY AUTOINCREMENT, who TEXT)")
    db.execute("INSERT INTO seats VALUES(1, ?)", (seats,))
    db.commit()
    db.close()


def make_handler(path, mode, max_inside):
    lock = threading.Lock()
    gate = threading.BoundedSemaphore(max_inside)

    def try_book(who):
        db = sqlite3.connect(path, timeout=30, isolation_level=None)   # autocommit
        try:
            n = db.execute("SELECT left FROM seats WHERE id=1").fetchone()[0]
            time.sleep(PAUSE)                                          # gap between check and update
            if n > 0:
                db.execute("UPDATE seats SET left=? WHERE id=1", (n - 1,))
                db.execute("INSERT INTO bookings(who) VALUES(?)", (who,))
                return 200, "booked"
            return 409, "sold out"
        finally:
            db.close()

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *a):
            pass

        def reply(self, code, text, extra=None):
            body = json.dumps({"status": text}).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                self.reply(200, "ok")
            else:
                self.reply(404, "not found")

        def do_POST(self):
            who = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}").get("who", "?")
            if mode == "gate":
                if not gate.acquire(blocking=False):
                    self.reply(429, "abhi ruko", {"Retry-After": "1"})
                    return
                try:
                    with lock:
                        code, text = try_book(who)
                finally:
                    gate.release()
            elif mode == "lock":
                with lock:
                    code, text = try_book(who)
            else:
                code, text = try_book(who)
            self.reply(code, text)

    return H


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128     # macOS caps the listen backlog at 128 (kern.ipc.somaxconn)


def start(path, mode, port, max_inside=8):
    srv = Server(("127.0.0.1", port), make_handler(path, mode, max_inside))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    import os
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="lock", choices=["nolock", "lock", "gate"])
    ap.add_argument("--port", type=int, default=8703)
    a = ap.parse_args()
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "manual.db")
    if os.path.exists(p):
        os.remove(p)
    init_db(p, 10)
    s = start(p, a.mode, a.port)
    print("toy booking server, mode %s, 127.0.0.1:%d (Ctrl+C to stop)" % (a.mode, a.port))
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        s.shutdown()
        os.remove(p)
