"""make_data.py: Banake Dekha 5/5 (SCROLL). Creates the toy feed database.   (Python 3.9+, standard library only)

    python3 make_data.py                 # 1,000,000 posts -> data/feed.db (about 75 MB)
    python3 make_data.py --rows 100000   # a smaller file, data/feed_100000.db

One table, filled with one recursive query, the same rows every time:
    posts(id INTEGER PRIMARY KEY, user_id INTEGER, created_at INTEGER, caption TEXT)
created_at goes up with id (a new post every 7 seconds), so "newest first" = created_at DESC, id DESC.
Index for the feed order: idx_feed ON posts(created_at DESC, id DESC).
"""
import os
import sqlite3
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROWS = 1_000_000


def db_path(rows):
    name = "feed.db" if rows == DEFAULT_ROWS else "feed_%d.db" % rows
    return os.path.join(HERE, "data", name)


def make(rows, quiet=False):
    path = db_path(rows)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    t0 = time.perf_counter()
    con = sqlite3.connect(path)
    con.executescript("""
        PRAGMA journal_mode = OFF;
        PRAGMA synchronous = OFF;
        CREATE TABLE posts(id INTEGER PRIMARY KEY, user_id INTEGER, created_at INTEGER, caption TEXT);
    """)
    con.execute("""
        WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < ?)
        INSERT INTO posts
        SELECT i, (i * 7919) % 50000, 1700000000 + i * 7, printf('caption number %d about nothing in particular', i)
        FROM n""", (rows,))
    con.execute("CREATE INDEX idx_feed ON posts(created_at DESC, id DESC)")
    con.commit()
    con.execute("ANALYZE")
    con.commit()
    count = con.execute("SELECT count(*) FROM posts").fetchone()[0]
    con.close()
    secs = time.perf_counter() - t0
    size = os.path.getsize(path)
    if not quiet:
        print("posts: %d   file: %s (%.1f MB)   made in %.1f s" % (count, os.path.relpath(path, HERE), size / 1e6, secs))
    return path, count, secs, size


if __name__ == "__main__":
    n = DEFAULT_ROWS
    if "--rows" in sys.argv:
        n = int(sys.argv[sys.argv.index("--rows") + 1])
    make(n)
