"""demo.py: Banake Dekha 3/5 (TATKAL). One command: python3 demo.py   (Python 3.9+, standard library only)

10 seats, 100 fake users. All 100 threads wait on one Barrier and send one POST /book at the same moment.
The same crowd hits the toy server three times, each on a fresh database:
  RUN 1  nolock  check-then-update with no lock
  RUN 2  lock    the same code inside one threading.Lock()
  RUN 3  gate    lock + waiting room: at most MAX_INSIDE inside at once, the rest get 429 + Retry-After
Writes terminal.txt (this console output) and results.json (every number shown in the reel).
Toy version, one machine, localhost only. Not how IRCTC or any real booking site is built.
"""
import datetime
import http.client
import json
import os
import platform
import random
import sqlite3
import threading
import time

import booking

CONFIG = {"seats": 10, "clients": 100, "max_inside": 8, "pause_s": booking.PAUSE,
          "ports": {"nolock": 8701, "lock": 8702, "gate": 8703}}
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = []


def say(s=""):
    print(s, flush=True)
    OUT.append(s)


def crowd(port):
    n = CONFIG["clients"]
    bar = threading.Barrier(n + 1)
    codes, retries = [None] * n, [0] * n

    def user(i):
        body = json.dumps({"who": "u%d" % i})
        bar.wait()
        for attempt in range(4):
            try:
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
                c.request("POST", "/book", body=body, headers={"Content-Type": "application/json"})
                codes[i] = c.getresponse().status
                c.close()
                return
            except (ConnectionRefusedError, ConnectionResetError):
                retries[i] += 1
                time.sleep(0.01 * (attempt + 1))
        codes[i] = "refused"

    ts = [threading.Thread(target=user, args=(i,)) for i in range(n)]
    for t in ts:
        t.start()
    bar.wait()
    t0 = time.perf_counter()
    for t in ts:
        t.join()
    wall = time.perf_counter() - t0
    counts = {}
    for c in codes:
        counts[str(c)] = counts.get(str(c), 0) + 1
    return counts, wall, sum(retries)


def run(mode):
    path = os.path.join(HERE, "tatkal_%s.db" % mode)
    if os.path.exists(path):
        os.remove(path)
    booking.init_db(path, CONFIG["seats"])
    srv = booking.start(path, mode, CONFIG["ports"][mode], CONFIG["max_inside"])
    try:
        counts, wall, retries = crowd(CONFIG["ports"][mode])
    finally:
        srv.shutdown()
        srv.server_close()
    db = sqlite3.connect(path)
    rows = db.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
    left = db.execute("SELECT left FROM seats").fetchone()[0]
    db.close()
    os.remove(path)
    return {"bookings": rows, "left_after": left, "status_counts": dict(sorted(counts.items())),
            "wall_s": round(wall, 3), "req_per_s": round(CONFIG["clients"] / wall), "conn_retries": retries}


def show(title, r):
    say(title)
    say("  tickets sold: %d   seats: %d   'left' in db after: %d" % (r["bookings"], CONFIG["seats"], r["left_after"]))
    say("  replies: " + "  ".join("%s x%d" % (k, v) for k, v in r["status_counts"].items()))
    say("  %.3f s for %d requests = %d req/s   connection retries: %d"
        % (r["wall_s"], CONFIG["clients"], r["req_per_s"], r["conn_retries"]))


def main():
    random.seed(42)
    today = datetime.date.today().isoformat()
    say("$ python3 demo.py")
    say("toy booking server · 127.0.0.1 · python %s · sqlite %s · %s"
        % (platform.python_version(), sqlite3.sqlite_version, today))
    say("%d seats · %d fake users · all send POST /book at the same moment" % (CONFIG["seats"], CONFIG["clients"]))
    say()
    res = {"date": today, "config": {k: v for k, v in CONFIG.items() if k != "ports"}}
    res["nolock"] = run("nolock")
    show("RUN 1 · BINA LOCK (check, then update)", res["nolock"])
    say()
    res["lock"] = run("lock")
    show("RUN 2 · LOCK (one at a time changes the seat count)", res["lock"])
    say()
    res["gate"] = run("gate")
    show("RUN 3 · LINE (lock + max %d inside, rest 429 + Retry-After: 1)" % CONFIG["max_inside"], res["gate"])
    say()
    ok = {
        "nolock oversold (bookings > seats)": res["nolock"]["bookings"] > CONFIG["seats"],
        "lock sold exactly the seats": res["lock"]["bookings"] == CONFIG["seats"],
        "gate sold exactly the seats": res["gate"]["bookings"] == CONFIG["seats"],
        "gate told some to wait (429 > 0)": res["gate"]["status_counts"].get("429", 0) > 0,
    }
    for k, v in ok.items():
        say("check: %-36s %s" % (k, "ok" if v else "FAILED"))
    res["checks"] = ok
    with open(os.path.join(HERE, "results.json"), "w") as f:
        json.dump(res, f, indent=1)
    with open(os.path.join(HERE, "terminal.txt"), "w") as f:
        f.write("\n".join(OUT) + "\n")
    assert all(ok.values()), "a claim from the face lines is not supported by this run"


if __name__ == "__main__":
    main()
