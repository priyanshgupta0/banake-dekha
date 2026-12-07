"""demo.py: Banake Dekha 5/5 (SCROLL). One command:   (Python 3.9+, standard library only)

    python3 demo.py           # full run: 1,000,000 posts, pages 1 to 50,000, 30 timed runs each (about 1 minute)
    python3 demo.py --quick   # quick check: 100,000 posts, pages 1 to 5,000, 10 timed runs each (a few seconds)

A feed shows the newest posts first, 20 per page. Two ways to ask the database for the next page:
  OFFSET   SELECT ... ORDER BY created_at DESC, id DESC LIMIT 20 OFFSET (page-1)*20
           "skip this many posts, then give me 20". The database still walks past every skipped post.
  CURSOR   SELECT ... WHERE (created_at, id) < (?, ?) ORDER BY created_at DESC, id DESC LIMIT 20
           "give me the 20 posts after this one" (keyset pagination). The (created_at, id) of the last post
           already shown is the cursor; the index jumps straight to it.
For each page: 3 warm-up runs, then the timed runs (time.perf_counter); median and fastest in milliseconds.
Checks: both ways return the same rows; new posts arriving mid-scroll repeat rows with OFFSET, not with the cursor;
and the cursor's limit: it cannot jump to page N, it has to walk every page before it.
Writes terminal.txt (this console output) and results.json (every number shown in the reel);
--quick writes terminal_quick.txt and results_quick.json instead.
Toy version: one SQLite file on one computer, warm cache, plain numbered posts, no ranking.
It is not how Instagram or any real app builds its feed.
"""
import datetime
import json
import os
import platform
import sqlite3
import statistics
import sys
import time

import make_data

QUICK = "--quick" in sys.argv
ROWS = 100_000 if QUICK else make_data.DEFAULT_ROWS
PAGE = 20
PAGES = [1, 500, 2500, 5000] if QUICK else [1, 1000, 5000, 25000, 50000]
DEEP = PAGES[-1]           # the last page: ratio, checks and the cursor walk (50,000 in the full run)
MID = PAGES[-2]            # the new-posts check needs a page after it (25,000 in the full run)
WARMUP, REPS = 3, (10 if QUICK else 30)
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = []

Q_OFFSET = ("SELECT id, created_at, caption FROM posts ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?")
Q_CURSOR = ("SELECT id, created_at, caption FROM posts WHERE (created_at, id) < (?, ?) "
            "ORDER BY created_at DESC, id DESC LIMIT ?")
Q_FIRST = "SELECT id, created_at, caption FROM posts ORDER BY created_at DESC, id DESC LIMIT ?"


def say(s=""):
    print(s, flush=True)
    OUT.append(s)


def offset_page(con, page):
    return con.execute(Q_OFFSET, (PAGE, (page - 1) * PAGE)).fetchall()


def cursor_page(con, cursor):
    if cursor is None:
        return con.execute(Q_FIRST, (PAGE,)).fetchall()
    return con.execute(Q_CURSOR, (cursor[0], cursor[1], PAGE)).fetchall()


def cursor_of(rows):
    """the cursor = (created_at, id) of the last post on a page"""
    return (rows[-1][1], rows[-1][0])


def cursor_before(con, page):
    """the cursor a reader holds when asking for this page (last post of the page before). Not timed."""
    if page == 1:
        return None
    return cursor_of(offset_page(con, page - 1))


def timed(fn):
    for _ in range(WARMUP):
        fn()
    ms = []
    for _ in range(REPS):
        t0 = time.perf_counter()
        fn()
        ms.append((time.perf_counter() - t0) * 1000)
    return {"median_ms": round(statistics.median(ms), 3), "min_ms": round(min(ms), 3)}


def plan(con, sql, args):
    return " | ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql, args))


def fmt(ms):
    return "%.3f ms" % ms if ms < 1 else "%.1f ms" % ms


def main():
    today = datetime.date.today().isoformat()
    say("$ python3 demo.py" + (" --quick" if QUICK else ""))
    say("toy feed · SQLite %s · python %s · %s" % (sqlite3.sqlite_version, platform.python_version(), today))
    path, count, make_s, size = make_data.make(ROWS, quiet=True)
    say("posts: %s in one table   file: %.0f MB   made in %.2f s" % (format(count, ","), size / 1e6, make_s))
    say("page = %d posts, newest first   timed runs per page: %d (after %d warm-up)" % (PAGE, REPS, WARMUP))
    con = sqlite3.connect(path, isolation_level=None)

    res = {"date": today, "rows": count, "page_size": PAGE, "pages": PAGES, "reps": REPS, "warmup": WARMUP,
           "sqlite": sqlite3.sqlite_version, "python": platform.python_version(), "machine": platform.machine(),
           "db_mb": round(size / 1e6, 1), "make_s": round(make_s, 2), "quick": QUICK,
           "offset": {}, "cursor": {}, "ratio": {}, "pages_equal": {}}

    say()
    say("RUN 1 · OFFSET (skip, then take %d)" % PAGE)
    for p in PAGES:
        r = timed(lambda: offset_page(con, p))
        res["offset"][str(p)] = r
        say("  page %7s   skips %9s posts   median %10s   fastest %10s"
            % (format(p, ","), format((p - 1) * PAGE, ","), fmt(r["median_ms"]), fmt(r["min_ms"])))

    say()
    say("RUN 2 · CURSOR (start after the last post seen)")
    for p in PAGES:
        cur = cursor_before(con, p)
        r = timed(lambda: cursor_page(con, cur))
        res["cursor"][str(p)] = r
        res["pages_equal"][str(p)] = cursor_page(con, cur) == offset_page(con, p)
        say("  page %7s   skips %9s posts   median %10s   fastest %10s"
            % (format(p, ","), "0", fmt(r["median_ms"]), fmt(r["min_ms"])))

    for p in PAGES:
        res["ratio"][str(p)] = round(res["offset"][str(p)]["median_ms"] / res["cursor"][str(p)]["median_ms"], 1)

    res["plan_offset"] = plan(con, Q_OFFSET, (PAGE, (DEEP - 1) * PAGE))
    res["plan_cursor"] = plan(con, Q_CURSOR, (0, 0, PAGE))

    # the cursor's limit: no jump to page N; it has to walk every page before it
    walks = []
    for _ in range(3):
        t0 = time.perf_counter()
        cur = None
        for _ in range(DEEP):
            rows = cursor_page(con, cur)
            cur = cursor_of(rows)
        walks.append((time.perf_counter() - t0) * 1000)
    walk_rows = rows
    res["walk"] = {"to_page": DEEP, "queries": DEEP, "median_ms": round(statistics.median(walks), 1),
                   "same_rows_as_offset": walk_rows == offset_page(con, DEEP)}

    # new posts arrive between two pages (inside a transaction that is rolled back)
    before = con.execute("SELECT count(*), max(id) FROM posts").fetchone()
    next_page_before = offset_page(con, MID + 1)
    con.execute("BEGIN")
    a = offset_page(con, MID)
    top = con.execute("SELECT max(id), max(created_at) FROM posts").fetchone()
    for k in (1, 2, 3):
        con.execute("INSERT INTO posts VALUES (?, 1, ?, 'a new post')", (top[0] + k, top[1] + 7 * k))
    b_off = offset_page(con, MID + 1)
    b_cur = cursor_page(con, cursor_of(a))
    con.execute("ROLLBACK")
    after = con.execute("SELECT count(*), max(id) FROM posts").fetchone()
    ids_a = {r[0] for r in a}
    res["new_posts"] = {"inserted": 3, "page": MID,
                        "repeats_offset": sum(r[0] in ids_a for r in b_off),
                        "repeats_cursor": sum(r[0] in ids_a for r in b_cur),
                        "cursor_page_is_true_next": b_cur == next_page_before,
                        "rolled_back": before == after}
    con.close()

    o, c = res["offset"], res["cursor"]
    say()
    say("last page %s: OFFSET takes %.1fx the cursor's time (median %s vs %s)"
        % (format(DEEP, ","), res["ratio"][str(DEEP)], fmt(o[str(DEEP)]["median_ms"]), fmt(c[str(DEEP)]["median_ms"])))
    say("plan OFFSET: " + res["plan_offset"])
    say("plan CURSOR: " + res["plan_cursor"])
    say()
    say("LIMIT · cursor cannot jump to page %s: walked %s pages one by one = %s queries, %.1f ms (median of 3)"
        % (format(DEEP, ","), format(DEEP, ","), format(DEEP, ","), res["walk"]["median_ms"]))
    n = res["new_posts"]
    say("new posts: 3 arrive after page %s is shown -> next page repeats %d posts with OFFSET, %d with the cursor"
        % (format(MID, ","), n["repeats_offset"], n["repeats_cursor"]))
    say()

    checks = {
        "both ways return the same posts": all(res["pages_equal"].values()) and res["walk"]["same_rows_as_offset"],
        "offset: deep page slower than page 1": o[str(DEEP)]["median_ms"] > o["1"]["median_ms"],
        "deep page: offset > 3x cursor": o[str(DEEP)]["median_ms"] > 3 * c[str(DEEP)]["median_ms"],
        "cursor: deep page < 3x its page 1": c[str(DEEP)]["median_ms"] < 3 * c["1"]["median_ms"],
        "new posts: cursor repeats nothing": n["repeats_cursor"] == 0 and n["cursor_page_is_true_next"],
        "database unchanged after the check": n["rolled_back"],
    }
    res["checks"] = checks
    for k, v in checks.items():
        say("check: %-38s %s" % (k, "ok" if v else "FAILED"))

    tag = "_quick" if QUICK else ""
    with open(os.path.join(HERE, "terminal%s.txt" % tag), "w") as f:
        f.write("\n".join(OUT) + "\n")
    with open(os.path.join(HERE, "results%s.json" % tag), "w") as f:
        json.dump(res, f, indent=1)
    if not all(checks.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
