"""demo.py: Banake Dekha 2/5 (TICK). One command: python3 demo.py   (Python 3.9+, standard library only)

RUN 1  store and forward: alice sends two messages while bob is offline; message 2's ack is lost (simulated in
       alice's client) and she retries with the same client_id. Bob comes online, gets both, opens the chat, reads.
RUN 2  no line (QUEUE=False): same send while bob is offline; the server keeps nothing, bob gets nothing.
RUN 3  the same retry without a client_id: the server cannot tell it is a retry and stores a second copy.

Writes terminal.txt (this console output) and results.json (every number shown in the reel). Toy version, one computer,
localhost only, no encryption, no real users. Not how any real chat app is built.
"""
import datetime
import http.client
import json
import os
import platform
import sqlite3
import threading
import time

import chat

CONFIG = {
    "port": 8702,
    "offline_seconds": 4.0,     # bob does not call /inbox before this
    "read_delay": 1.0,          # bob opens the chat this long after he got the messages
    "msg2_after": 0.5,          # alice sends message 2 this long after message 1
    "ack_wait": 0.3,            # alice waits this long for an ack she never "gets" before she retries message 2
    "poll_every": 0.25,         # alice asks /status this often (her ticks)
    "noqueue_offline": 1.5,     # RUN 2: bob offline this long
    "online_window": 1.0,       # RUN 2: the server counts bob online if he called /inbox in the last 1.0 s
}
HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "chat.db")
OUT = []


def say(s=""):
    print(s, flush=True)
    OUT.append(s)


def call(method, path, body=None):
    c = http.client.HTTPConnection("127.0.0.1", CONFIG["port"], timeout=5)
    data = json.dumps(body).encode() if body is not None else None
    c.request(method, path, body=data, headers={"Content-Type": "application/json"} if data else {})
    r = c.getresponse()
    out = json.loads(r.read())
    c.close()
    return out


TICK = {"sent": "1 tick", "delivered": "2 ticks", "read": "blue"}


def fresh_server(clock, queue=True):
    if os.path.exists(DB):
        os.remove(DB)
    return chat.start(CONFIG["port"], DB, clock, queue=queue, online_window=CONFIG["online_window"])


def stop(srv):
    srv.shutdown()
    srv.server_close()
    if os.path.exists(DB):
        os.remove(DB)


def run1():
    t0 = time.monotonic()
    clock = lambda: time.monotonic() - t0
    srv = fresh_server(clock)
    say("RUN 1 · store and forward · bob offline for %.1f s" % CONFIG["offline_seconds"])
    log, seen, ids = [], {}, []
    done = threading.Event()

    def alice_poll():          # alice's phone asks the server for the state of her messages
        while not done.is_set():
            for i in list(ids):
                st = call("GET", "/status?id=%d" % i)
                if seen.get(i) != st["state"]:
                    seen[i] = st["state"]
                    t = st["t_" + st["state"]]
                    log.append({"t": t, "id": i, "state": st["state"]})
                    say("t=%5.2f  msg%d %-9s (%s)" % (t, i, st["state"].upper(), TICK[st["state"]]))
            if len(ids) == 2 and all(seen.get(i) == "read" for i in ids):
                done.set()
            time.sleep(CONFIG["poll_every"])

    r1 = call("POST", "/send", {"from": "alice", "to": "bob", "text": "kal milte hain?", "client_id": "a-1"})
    ids.append(r1["id"])
    th = threading.Thread(target=alice_poll, daemon=True)
    th.start()
    time.sleep(CONFIG["msg2_after"])
    r2 = call("POST", "/send", {"from": "alice", "to": "bob", "text": "6 baje?", "client_id": "a-2"})
    # simulated: the ack for message 2 is lost on the way back, so alice's client does not know it arrived
    say("t=%5.2f  msg2 reaches the server, ack lost on the way back (simulated)" % r2["t"])
    time.sleep(CONFIG["ack_wait"])
    say("t=%5.2f  alice retries msg2, same client_id a-2" % clock())
    r2b = call("POST", "/send", {"from": "alice", "to": "bob", "text": "6 baje?", "client_id": "a-2"})
    rows_after_retry = call("GET", "/rows")["rows"]
    say("t=%5.2f  server: duplicate a-2 -> same msg%d, no new row · rows: %d" % (clock(), r2b["id"], rows_after_retry))
    # alice now has the ack for message 2: first tick (server time of the original send)
    seen[r2b["id"]] = "sent"
    log.append({"t": r2b["t"], "id": r2b["id"], "state": "sent"})
    say("t=%5.2f  msg%d SENT      (1 tick, ack of the retry)" % (clock(), r2b["id"]))
    ids.append(r2b["id"])
    assert r2b["id"] == r2["id"] and r2b["duplicate"]

    # bob is offline: nobody calls /inbox. Halfway, look at what the server holds.
    time.sleep(CONFIG["offline_seconds"] / 2 - clock())
    con = sqlite3.connect(DB)
    waiting = con.execute("SELECT COUNT(*) FROM messages WHERE receiver='bob' AND state='sent'").fetchone()[0]
    con.close()
    say("t=%5.2f  bob offline: %d messages waiting on the server, still SENT" % (clock(), waiting))
    time.sleep(max(0, CONFIG["offline_seconds"] - 0.02 - clock()))
    con = sqlite3.connect(DB)
    queued = con.execute("SELECT COUNT(*) FROM messages WHERE receiver='bob' AND state='sent'").fetchone()[0]
    delivered_early = con.execute("SELECT COUNT(*) FROM messages WHERE state != 'sent'").fetchone()[0]
    con.close()
    time.sleep(max(0, CONFIG["offline_seconds"] - clock()))

    inbox = call("GET", "/inbox?user=bob")
    got = [m["id"] for m in inbox["messages"]]
    say("t=%5.2f  bob online -> GET /inbox: %d messages %s" % (inbox["t"], len(got), got))
    time.sleep(CONFIG["read_delay"])
    rd = call("POST", "/read", {"user": "bob", "ids": got})
    say("t=%5.2f  bob opens the chat -> POST /read %s" % (rd["t"], rd["read"]))
    done.wait(5)
    th.join(2)

    msgs = {i: call("GET", "/status?id=%d" % i) for i in ids}
    say("")
    say("msg  sent   delivered  read")
    for i in ids:
        m = msgs[i]
        say("%-4d %5.2f  %9.2f  %5.2f" % (i, m["t_sent"], m["t_delivered"], m["t_read"]))
    order_kept = got == sorted(got) and got == ids
    say("order kept: %s · rows: %d · duplicates: %d" % (order_kept, call("GET", "/rows")["rows"], srv.counts["send_duplicate"]))
    counts = dict(srv.counts)
    stop(srv)
    # claims the face lines make
    for e in log:
        if e["state"] == "delivered":
            assert e["t"] >= CONFIG["offline_seconds"], "delivered before bob came back"
    assert delivered_early == 0 and queued == 2, "messages must wait as SENT while bob is offline"
    for i in ids:
        m = msgs[i]
        assert m["t_sent"] <= m["t_delivered"] <= m["t_read"], "states out of order"
    assert order_kept, "order not kept"
    assert rows_after_retry == 2 and counts["send_duplicate"] == 1, "retry created a second message"
    return {
        "msg1": {k: msgs[ids[0]][k] for k in ("t_sent", "t_delivered", "t_read")},
        "msg2": {k: msgs[ids[1]][k] for k in ("t_sent", "t_delivered", "t_read")},
        "state_log": log, "order_kept": order_kept, "queued_during_offline": queued,
        "rows": rows_after_retry, "duplicates_caught": counts["send_duplicate"], "send_calls": counts["send"],
        "status_polls": counts["status"],
    }


def run2():
    t0 = time.monotonic()
    clock = lambda: time.monotonic() - t0
    srv = fresh_server(clock, queue=False)
    say("RUN 2 · no line (QUEUE=False) · bob offline for %.1f s" % CONFIG["noqueue_offline"])
    r = call("POST", "/send", {"from": "alice", "to": "bob", "text": "kal milte hain?", "client_id": "a-1"})
    say("t=%5.2f  alice -> server: msg stored: %s (bob not online)" % (r["t"], r["stored"]))
    time.sleep(CONFIG["noqueue_offline"])
    inbox = call("GET", "/inbox?user=bob")
    say("t=%5.2f  bob online -> GET /inbox: %d messages" % (inbox["t"], len(inbox["messages"])))
    lost = srv.counts["send_dropped"]
    say("message lost: %d" % lost)
    stop(srv)
    assert len(inbox["messages"]) == 0 and lost == 1, "no-queue server should lose the offline message"
    return {"stored": r["stored"], "bob_got": len(inbox["messages"]), "lost": lost}


def run3():
    t0 = time.monotonic()
    clock = lambda: time.monotonic() - t0
    srv = fresh_server(clock)
    say("RUN 3 · same retry, without client_id")
    a = call("POST", "/send", {"from": "alice", "to": "bob", "text": "6 baje?"})
    b = call("POST", "/send", {"from": "alice", "to": "bob", "text": "6 baje?"})
    rows = call("GET", "/rows")["rows"]
    say("send -> msg%d, retry -> msg%d · rows: %d (bob would see it twice)" % (a["id"], b["id"], rows))
    stop(srv)
    assert rows == 2
    return {"rows": rows, "ids": [a["id"], b["id"]]}


if __name__ == "__main__":
    say("toy chat server on 127.0.0.1:%d · python %s · sqlite %s" % (CONFIG["port"], platform.python_version(), sqlite3.sqlite_version))
    say("")
    r1 = run1()
    say("")
    r2 = run2()
    say("")
    r3 = run3()
    say("")
    say("all checks passed")
    res = {"run_date": datetime.date.today().isoformat(), "config": CONFIG, **r1,
           "no_queue": r2, "retry_without_id": r3}
    json.dump(res, open(os.path.join(HERE, "results.json"), "w"), indent=1)
    open(os.path.join(HERE, "terminal.txt"), "w").write("\n".join(OUT) + "\n")
