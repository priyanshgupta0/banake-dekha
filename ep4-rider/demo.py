"""demo.py: Banake Dekha 4/5 (RIDER). One command: python3 demo.py   (Python 3.9+, standard library only)

One fake ride of 120 simulated seconds (the same ride every time). Three apps follow the rider's dot:
  RUN 1  poll_1s  asks GET /location every 1 simulated second
  RUN 2  poll_3s  asks GET /location every 3 simulated seconds
  RUN 3  push     opens GET /stream once; the server sends a new location only when the rider has moved
For each: requests, updates received, replies that brought nothing new, HTTP bytes, and how late the dot moved
(time from the rider's new fix to the app first seeing it, in simulated seconds).
SCALE (env, default 20) = simulated seconds per real second; SCALE=1 runs the ride in real time (2 min per mode).
Writes terminal.txt (this console output), results.json (every number) and trace.json
(every reply/event with its time, enough to replay the ride on a map).
Toy version, one machine, localhost only, one rider, one viewer. Not how Zomato, Swiggy or any real app is built.
"""
import datetime
import http.client
import json
import os
import platform
import time

import rider

SCALE = float(os.environ.get("SCALE", "20"))
PORTS = {"poll_1s": 8801, "poll_3s": 8802, "push": 8803}
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = []


def say(s=""):
    print(s, flush=True)
    OUT.append(s)


class App:
    """The viewer's side: remembers which fix it has and how late each new one arrived."""
    def __init__(self, ride):
        self.ride, self.last, self.delays, self.missed, self.unchanged, self.updates = ride, -1, [], 0, 0, 0
        self.trace = []                    # [simulated time, seq seen, new?] per reply or event (to replay the ride later)

    def got(self, fix):
        new = fix is not None and fix["seq"] > self.last
        self.trace.append([round(self.ride.now(), 3), fix["seq"] if fix else None, new])
        if not new:
            self.unchanged += 1            # asked, but nothing new
            return
        self.missed += fix["seq"] - self.last - 1   # fixes that happened between two asks and were never seen
        self.updates += 1
        if fix["seq"] > 0:                 # seq 0 is the start point, there before the app opened
            self.delays.append(self.ride.now() - fix["t"])
        self.last = fix["seq"]


def poll(srv, port, every):
    app = App(srv.ride)
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)   # one kept-alive connection
    k = 0
    while k * every <= rider.RIDE_SECONDS:
        wait = k * every / SCALE - (time.monotonic() - srv.ride.t0)
        if wait > 0:
            time.sleep(wait)
        c.request("GET", "/location")
        app.got(json.loads(c.getresponse().read()))
        k += 1
    c.close()
    return app


def push(srv, port):
    app = App(srv.ride)
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    c.request("GET", "/stream", headers={"Accept": "text/event-stream"})
    r = c.getresponse()
    while True:
        line = r.readline()
        if not line:
            break                          # ride over, server closed the stream
        if line.startswith(b"data: "):
            app.got(json.loads(line[6:]))
    c.close()
    return app


def run(mode):
    srv = rider.start(PORTS[mode], SCALE)
    t0 = time.perf_counter()
    try:
        app = push(srv, PORTS[mode]) if mode == "push" else poll(srv, PORTS[mode], 1 if mode == "poll_1s" else 3)
        while not srv.ride.done:
            time.sleep(0.01)
        time.sleep(0.05)                   # let the server finish counting the last reply
    finally:
        srv.shutdown()
        srv.server_close()
    st = dict(srv.stats)
    d = app.delays
    return {"requests": st["requests"], "events": st["events"], "updates_seen": app.updates,
            "fixes_missed": app.missed, "unchanged": app.unchanged,
            "request_bytes": st["request_bytes"], "response_bytes": st["response_bytes"],
            "total_bytes": st["request_bytes"] + st["response_bytes"],
            "delay_mean_s": round(sum(d) / len(d), 3), "delay_max_s": round(max(d), 3),
            "wall_s": round(time.perf_counter() - t0, 2)}, app.trace, [f["t"] for f in srv.ride.fixes]


def show(title, r):
    say(title)
    say("  requests: %d   updates seen: %d of %d   nothing new: %d   missed fixes: %d"
        % (r["requests"], r["updates_seen"], FIXES, r["unchanged"], r["fixes_missed"]))
    say("  bytes: %d sent + %d received = %d" % (r["request_bytes"], r["response_bytes"], r["total_bytes"]))
    say("  dot late by: %.2f s on average, %.2f s at worst" % (r["delay_mean_s"], r["delay_max_s"]))


FIXES = len(rider.fix_times())


def main():
    today = datetime.date.today().isoformat()
    say("$ python3 demo.py" if SCALE == 20 else "$ SCALE=%g python3 demo.py" % SCALE)
    say("toy rider server · 127.0.0.1 · python %s · %s" % (platform.python_version(), today))
    say("simulated ride: %d s, %d location fixes (only when the rider moves; stopped %g-%g s), clock x%g"
        % (rider.RIDE_SECONDS, FIXES, rider.STOP_S[0], rider.STOP_S[1], SCALE))
    say()
    res = {"date": today, "config": {"ride_seconds": rider.RIDE_SECONDS, "fixes": FIXES, "fix_gap_s": list(rider.GAP_S),
                                     "stop_s": list(rider.STOP_S), "scale": SCALE, "seed": rider.SEED}}
    trace = {}
    res["poll_1s"], trace["poll_1s"], trace["fix_t"] = run("poll_1s")
    show("RUN 1 · POLLING, har 1 s poocho", res["poll_1s"])
    say()
    res["poll_3s"], trace["poll_3s"], _ = run("poll_3s")
    show("RUN 2 · POLLING, har 3 s poocho", res["poll_3s"])
    say()
    res["push"], trace["push"], _ = run("push")
    show("RUN 3 · PUSH (server-sent events, one connection)", res["push"])
    say()
    ok = {
        "fast polling asked for nothing new": res["poll_1s"]["unchanged"] > 0,
        "slow polling: dot later than push": res["poll_3s"]["delay_mean_s"] > res["push"]["delay_mean_s"],
        "push used one request": res["push"]["requests"] == 1,
        "push delivered every fix": res["push"]["updates_seen"] == FIXES,
    }
    for k, v in ok.items():
        say("check: %-36s %s" % (k, "ok" if v else "FAILED"))
    res["checks"] = ok
    with open(os.path.join(HERE, "results.json"), "w") as f:
        json.dump(res, f, indent=1)
    trace["route"] = rider.ROUTE
    trace["fix_pos"] = [rider.position(t) for t in rider.fix_times()]
    with open(os.path.join(HERE, "trace.json"), "w") as f:
        json.dump(trace, f)
    with open(os.path.join(HERE, "terminal.txt"), "w") as f:
        f.write("\n".join(OUT) + "\n")
    assert all(ok.values()), "a claim of this episode is not supported by this run"


if __name__ == "__main__":
    main()
