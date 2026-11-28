"""demo.py: the same payment sent twice, without and with an idempotency key, on the toy wallet in wallet.py.
One command: python3 demo.py   (Python 3.9 standard library, localhost only, about 8 s)
Writes terminal.txt (the console output) and results.json (every number shown in the reel) next to this file."""
import http.client
import json
import os
import random
import socket
import sqlite3
import sys
import threading
import time
import uuid
from datetime import date

import wallet

CONFIG = {"port": 8701, "start_balance": 1000, "amount": 300, "first_timeout": 0.5, "retry_timeout": 3.0,
          "reply_delay": wallet.REPLY_DELAY}
HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "wallet.db")
random.seed(42)

out_lines = []


def say(s=""):
    print(s)
    out_lines.append(s)


def post(body, key, timeout):
    """one POST /pay; returns (status, replayed header, body) or None on timeout"""
    c = http.client.HTTPConnection("127.0.0.1", CONFIG["port"], timeout=timeout)
    h = {"Content-Type": "application/json"}
    if key:
        h["Idempotency-Key"] = key
    try:
        c.request("POST", "/pay", body=json.dumps(body), headers=h)
        r = c.getresponse()
        return r.status, r.getheader("X-Replayed"), r.read().decode()
    except socket.timeout:
        return None
    finally:
        c.close()


def fresh_db(srv):
    if os.path.exists(DB):
        os.remove(DB)
    wallet.init_db(DB, CONFIG["start_balance"])
    srv.requests = 0


def state():
    con = sqlite3.connect(DB)
    bal = con.execute("SELECT balance FROM accounts WHERE name='alice'").fetchone()[0]
    rows = con.execute("SELECT id, from_name, to_name, amount, idem_key FROM ledger ORDER BY id").fetchall()
    con.close()
    text = ["%d | %s -> %s | %d | key=%s" % (r[0], r[1], r[2], r[3], (r[4] or "-")[:8]) for r in rows]
    return bal, rows, text


def settle():
    time.sleep(CONFIG["reply_delay"] + 0.2)  # let a handler that is still in its slow reply finish


def pay_with_retry(key):
    body = {"from": "alice", "to": "shop", "amount": CONFIG["amount"]}
    keytxt = "  Idempotency-Key: %s" % key[:8] if key else ""
    say("POST /pay amount=%d%s  (timeout %.1fs)" % (CONFIG["amount"], keytxt, CONFIG["first_timeout"]))
    t0 = time.monotonic()
    r = post(body, key, CONFIG["first_timeout"])
    if r is None:
        say("  -> timeout after %.1fs, no reply" % (time.monotonic() - t0))
        say("retry POST /pay amount=%d%s  (timeout %.1fs)" % (CONFIG["amount"], keytxt, CONFIG["retry_timeout"]))
        t1 = time.monotonic()
        r = post(body, key, CONFIG["retry_timeout"])
        took = time.monotonic() - t1
    else:
        took = time.monotonic() - t0
    status, replayed, resp = r
    say("  -> %d %s  (%.2fs)%s" % (status, resp, took, "  X-Replayed: %s" % replayed if replayed else ""))
    return status, replayed, round(took, 2)


def run():
    start = time.monotonic()
    srv = wallet.make_server(CONFIG["port"], DB)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    res = {"run_date": date.today().isoformat(), "config": dict(CONFIG)}
    say("$ python3 demo.py")
    say("toy wallet on 127.0.0.1:%d, reply delay %.1fs after the money moves" % (CONFIG["port"], CONFIG["reply_delay"]))

    # 1) plain: no key
    fresh_db(srv)
    b0 = state()[0]
    say()
    say("RUN 1: no key   alice=%d" % b0)
    st, rp, took = pay_with_retry(None)
    settle()
    bal, rows, text = state()
    say("requests received: %d" % srv.requests)
    say("alice: %d -> %d" % (b0, bal))
    say("ledger rows: %d" % len(rows))
    for line in text:
        say("  " + line)
    res["plain"] = {"balance_before": b0, "balance_after": bal, "ledger_rows": len(rows), "requests": srv.requests,
                    "retry_status": st, "retry_seconds": took}
    res["ledger_text_plain"] = text

    # 2) with an idempotency key, same flow
    fresh_db(srv)
    key = str(uuid.UUID(int=random.Random(42).getrandbits(128), version=4))
    b0 = state()[0]
    say()
    say("RUN 2: with key   alice=%d" % b0)
    st, rp, took = pay_with_retry(key)
    settle()
    bal, rows, text = state()
    say("requests received: %d" % srv.requests)
    say("alice: %d -> %d" % (b0, bal))
    say("ledger rows: %d" % len(rows))
    for line in text:
        say("  " + line)
    res["key"] = {"balance_before": b0, "balance_after": bal, "ledger_rows": len(rows), "requests": srv.requests,
                  "replayed_header": rp, "idempotency_key": key[:8], "retry_status": st, "retry_seconds": took}
    res["ledger_text_key"] = text

    # 3) double tap: the same key sent twice at the same moment
    fresh_db(srv)
    dkey = str(uuid.UUID(int=random.Random(7).getrandbits(128), version=4))
    gate = threading.Barrier(2)
    got = []

    def tap():
        gate.wait()
        got.append(post({"from": "alice", "to": "shop", "amount": CONFIG["amount"]}, dkey, CONFIG["retry_timeout"]))

    say()
    say("RUN 3: double tap, same key, two requests at once")
    ths = [threading.Thread(target=tap) for _ in range(2)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    bal, rows, text = state()
    reps = sorted((g[1] or "-") for g in got if g)
    say("replies: %s" % ", ".join("%d X-Replayed: %s" % (g[0], g[1]) for g in sorted((g for g in got if g), key=lambda g: g[1])))
    say("alice: %d -> %d" % (CONFIG["start_balance"], bal))
    say("ledger rows: %d" % len(rows))
    res["double_tap"] = {"requests": srv.requests, "ledger_rows": len(rows), "balance_after": bal, "replayed": reps}

    # 4) the same key again with a different amount: rejected
    fresh_db(srv)
    post({"from": "alice", "to": "shop", "amount": CONFIG["amount"]}, dkey, CONFIG["retry_timeout"])
    r = post({"from": "alice", "to": "shop", "amount": CONFIG["amount"] + 1}, dkey, CONFIG["retry_timeout"])
    say()
    say("RUN 4: same key, different amount -> %d %s" % (r[0], r[2]))
    res["same_key_other_amount_status"] = r[0]

    srv.shutdown()
    srv.server_close()
    os.remove(DB)
    res["wall_seconds"] = round(time.monotonic() - start, 2)
    say()
    say("done in %.1fs" % res["wall_seconds"])

    # the claims the face lines make
    assert res["plain"]["ledger_rows"] == 2, "plain run did not debit twice"
    assert res["key"]["ledger_rows"] == 1, "key run did not debit once"
    assert res["key"]["replayed_header"] == "true", "retry was not a replay"
    assert res["double_tap"]["ledger_rows"] == 1, "double tap debited twice"
    return res


if __name__ == "__main__":
    res = run()
    with open(os.path.join(HERE, "terminal.txt"), "w") as f:
        f.write("\n".join(out_lines) + "\n")
    with open(os.path.join(HERE, "results.json"), "w") as f:
        json.dump(res, f, indent=1)
    sys.exit(0)
