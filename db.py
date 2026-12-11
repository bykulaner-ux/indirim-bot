import sqlite3
import statistics
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS products(
  id INTEGER PRIMARY KEY, source TEXT, ext_id TEXT, title TEXT, url TEXT, category TEXT,
  first_seen REAL, last_seen REAL, last_price REAL, UNIQUE(source, ext_id));
CREATE TABLE IF NOT EXISTS prices(product_id INTEGER, ts REAL, price REAL);
CREATE INDEX IF NOT EXISTS ix_prices ON prices(product_id, ts);
CREATE TABLE IF NOT EXISTS alerts(product_id INTEGER, ts REAL, price REAL);
CREATE TABLE IF NOT EXISTS health(source TEXT PRIMARY KEY, ts REAL, ok INTEGER, items INTEGER, error TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS queue(id INTEGER PRIMARY KEY, ts REAL, text TEXT);
"""


class DB:
    def __init__(self, path):
        self.c = sqlite3.connect(path, check_same_thread=False)
        self.c.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.c.executescript(SCHEMA)

    def q(self, sql, args=(), one=False):
        with self.lock:
            cur = self.c.execute(sql, args)
            rows = cur.fetchall()
            self.c.commit()
            return (rows[0] if rows else None) if one else rows

    # --- ayarlar ---
    def get(self, key, default=None):
        r = self.q("SELECT value FROM settings WHERE key=?", (key,), one=True)
        return r["value"] if r else default

    def set(self, key, value):
        self.q("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, str(value)))

    # --- ürünler ---
    def upsert(self, source, ext_id, title, url, category, price, now=None):
        """Kaydeder; (ürün_id, önceki_fiyat) döner."""
        now = now or time.time()
        with self.lock:
            r = self.q("SELECT id, last_price FROM products WHERE source=? AND ext_id=?", (source, ext_id), one=True)
            if r:
                pid, prev = r["id"], r["last_price"]
                self.q("UPDATE products SET title=?, url=?, last_seen=?, last_price=?, category=? WHERE id=?",
                       (title, url, now, price, category, pid))
            else:
                self.q("INSERT INTO products(source,ext_id,title,url,category,first_seen,last_seen,last_price)"
                       " VALUES(?,?,?,?,?,?,?,?)", (source, ext_id, title, url, category, now, now, price))
                pid = self.q("SELECT last_insert_rowid() AS i", one=True)["i"]
                prev = None
            if prev is None or abs(prev - price) > 0.009:
                self.q("INSERT INTO prices VALUES(?,?,?)", (pid, now, price))
            return pid, prev

    def history(self, pid, days, now=None):
        now = now or time.time()
        return [r["price"] for r in self.q("SELECT price FROM prices WHERE product_id=? AND ts>=? ORDER BY ts",
                                           (pid, now - days * 86400))]

    def baseline(self, pid, prev, now=None):
        """Karşılaştırma fiyatı: son 14 günün medyanı (sahte indirime karşı)."""
        now = now or time.time()
        rows = self.q("SELECT price, ts FROM prices WHERE product_id=? AND ts>=? ORDER BY ts",
                      (pid, now - 14 * 86400))
        older = [r["price"] for r in rows[:-1]]  # son kaydı (yeni fiyat) hariç tut
        if len(older) >= 3:
            return max(prev, statistics.median(older)) if prev else statistics.median(older)
        return prev

    def low30(self, pid, now=None):
        h = self.history(pid, 30, now)[:-1]
        return min(h) if h else None

    def last_alert(self, pid):
        return self.q("SELECT ts, price FROM alerts WHERE product_id=? ORDER BY ts DESC LIMIT 1", (pid,), one=True)

    def add_alert(self, pid, price):
        self.q("INSERT INTO alerts VALUES(?,?,?)", (pid, time.time(), price))

    def recent_in_category(self, category, hours=36):
        return self.q("SELECT * FROM products WHERE category=? AND last_seen>=?",
                      (category, time.time() - hours * 3600))

    def search(self, words=()):
        sql = "SELECT * FROM products WHERE last_seen>=?" + "".join(" AND lower(title) LIKE ?" for _ in words)
        return self.q(sql + " ORDER BY last_price", [time.time() - 3 * 86400] + [f"%{w}%" for w in words])

    # --- sağlık ---
    def health_set(self, source, ok, items=0, error=""):
        self.q("INSERT OR REPLACE INTO health VALUES(?,?,?,?,?)", (source, time.time(), int(ok), items, error))

    def health_all(self):
        return self.q("SELECT * FROM health ORDER BY source")

    def counts(self):
        return self.q("SELECT (SELECT count(*) FROM products) AS p, (SELECT count(*) FROM prices) AS pr,"
                      " (SELECT count(*) FROM alerts) AS a", one=True)

    # --- sessiz saat kuyruğu ---
    def enqueue(self, text):
        self.q("INSERT INTO queue(ts,text) VALUES(?,?)", (time.time(), text))

    def dequeue_all(self):
        with self.lock:
            rows = self.q("SELECT * FROM queue ORDER BY id")
            self.q("DELETE FROM queue")
            return [r["text"] for r in rows]
