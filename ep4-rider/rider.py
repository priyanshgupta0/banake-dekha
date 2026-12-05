"""rider.py: toy live-location server for Banake Dekha 4/5 (RIDER). Python 3.9+, standard library only.

A fake rider moves along a made-up route and reports a new location (a "fix") whenever it has moved.
The server offers the same rider two ways:
  GET /location   polling: the latest fix as JSON. The app has to ask again and again.
  GET /stream     push (server-sent events): the app connects once, the server writes one
                  "data: {...}" event per new fix and keeps the connection open until the ride ends.
Every byte of every request and reply is counted on the server (HTTP only, no TCP/TLS overhead).

Simulation clock: SCALE simulated seconds pass per real second (SCALE=1 is real time).
Toy version on one machine: localhost only, one rider, one viewer.
Not how Zomato, Swiggy or any real app is built; we do not know how they built theirs.
usage (own terminal, optional): python3 rider.py --port 8801 --scale 1   then open /stream with curl -N
"""
import argparse
import json
import math
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RIDE_SECONDS = 120          # length of the ride in simulated seconds
GAP_S = (2.0, 4.0)          # while moving, the rider reports every 2 to 4 simulated seconds (about 3)
STOP_S = (50.0, 65.0)       # a stop at a red light: no movement, so no new fix
SEED = 4

# made-up route: a few straight streets (lat, lng); not a real place
ROUTE = [(26.9000, 75.8000), (26.9040, 75.8000), (26.9040, 75.8060), (26.9090, 75.8060), (26.9090, 75.8120)]


def fix_times(seed=SEED):
    """When the rider has moved and reports, in simulated seconds. Same seed = the same ride every time."""
    rnd = random.Random(seed)
    t, out = 0.0, [0.0]
    while True:
        t += rnd.uniform(*GAP_S)
        if STOP_S[0] < t < STOP_S[1]:
            t = STOP_S[1]
        if t >= RIDE_SECONDS:
            return out
        out.append(round(t, 3))


def position(t):
    """Point on the route at simulated time t; the rider does not move during the stop."""
    moving = RIDE_SECONDS - (STOP_S[1] - STOP_S[0])
    m = min(t, STOP_S[0]) + max(0.0, t - STOP_S[1])
    frac = min(1.0, m / moving)
    legs = [math.dist(a, b) for a, b in zip(ROUTE, ROUTE[1:])]
    d = frac * sum(legs)
    for (a, b), L in zip(zip(ROUTE, ROUTE[1:]), legs):
        if d <= L:
            k = d / L
            return round(a[0] + (b[0] - a[0]) * k, 6), round(a[1] + (b[1] - a[1]) * k, 6)
        d -= L
    return ROUTE[-1]


class Ride:
    def __init__(self, scale):
        self.scale = scale
        self.times = fix_times()
        self.fixes = []            # published so far: {"seq", "lat", "lng", "t"}
        self.done = False
        self.cond = threading.Condition()
        self.t0 = None

    def now(self):
        """Simulated seconds since the ride started (shared clock for server and clients)."""
        return (time.monotonic() - self.t0) * self.scale

    def run(self):
        self.t0 = time.monotonic()
        for seq, t in enumerate(self.times):
            wait = t / self.scale - (time.monotonic() - self.t0)
            if wait > 0:
                time.sleep(wait)
            lat, lng = position(t)
            with self.cond:   # "t" = the moment the fix is made available, the start of the dot's delay
                self.fixes.append({"seq": seq, "lat": lat, "lng": lng, "t": round(self.now(), 4)})
                self.cond.notify_all()
        wait = RIDE_SECONDS / self.scale - (time.monotonic() - self.t0)
        if wait > 0:
            time.sleep(wait)
        with self.cond:
            self.done = True
            self.cond.notify_all()

    def latest(self):
        with self.cond:
            return self.fixes[-1] if self.fixes else None


class Counter:
    """Wraps the socket files so every byte in and out is counted."""
    def __init__(self, f, stats, key):
        self.f, self.stats, self.key = f, stats, key

    def write(self, b):
        self.stats[self.key] += len(b)
        return self.f.write(b)

    def readline(self, *a):
        b = self.f.readline(*a)
        self.stats[self.key] += len(b)
        return b

    def read(self, *a):
        b = self.f.read(*a)
        self.stats[self.key] += len(b)
        return b

    def __getattr__(self, name):
        return getattr(self.f, name)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"   # keep-alive, like a browser or app reusing its connection

    def setup(self):
        super().setup()
        st = self.server.stats
        self.rfile = Counter(self.rfile, st, "request_bytes")
        self.wfile = Counter(self.wfile, st, "response_bytes")

    def log_message(self, *a):
        pass

    def do_GET(self):
        st, ride = self.server.stats, self.server.ride
        if self.path == "/location":
            st["requests"] += 1
            body = json.dumps(ride.latest()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/stream":
            st["requests"] += 1
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            sent = -1
            while True:
                with ride.cond:
                    while not ride.done and (not ride.fixes or ride.fixes[-1]["seq"] == sent):
                        ride.cond.wait()
                    new = [f for f in ride.fixes if f["seq"] > sent]
                    done = ride.done
                for f in new:   # only when the rider has moved is there anything to send
                    self.wfile.write(("data: %s\n\n" % json.dumps(f)).encode())
                    self.wfile.flush()
                    st["events"] += 1
                    sent = f["seq"]
                if done:
                    break
            self.close_connection = True
        else:
            body = b"not found\n"
            self.send_response(404)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)


def start(port, scale):
    """Start a fresh ride and its server in background threads. Returns the server (stop with shutdown())."""
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    srv.stats = {"requests": 0, "events": 0, "request_bytes": 0, "response_bytes": 0}
    srv.ride = Ride(scale)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=srv.ride.run, daemon=True).start()
    while not srv.ride.fixes:      # the first fix (start point) exists before anyone asks
        time.sleep(0.001)
    return srv


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8801)
    ap.add_argument("--scale", type=float, default=1)
    a = ap.parse_args()
    s = start(a.port, a.scale)
    print("ride started on http://127.0.0.1:%d  (GET /location, GET /stream)  Ctrl+C to stop" % a.port)
    try:
        while not s.ride.done:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    s.shutdown()
    print(json.dumps(s.stats))
