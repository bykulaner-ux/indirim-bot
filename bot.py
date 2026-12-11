#!/usr/bin/env python3
"""İndirim Botu — Türkiye teknoloji fiyat takibi + Telegram bildirimi.

Kullanım:
  python bot.py          # sürekli çalışır (systemd bununla başlatır)
  python bot.py test     # her kaynağı bir kez dener, hangisi çalışıyor gösterir
  python bot.py once     # tek tur tarar, bildirimleri ekrana yazar
"""
import html
import logging
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import quote_plus

import yaml

from db import DB
from fetcher import Blocked, Fetcher, RobotsBlocked
from matcher import has_word, norm, same_product
from parsers import parse_listing, parse_offers
from stores import AGGREGATORS, OTHER_STORES, STORES, all_store_aliases
from tg import Telegram

BASE = os.path.dirname(os.path.abspath(__file__))
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bot")


def tl(x):
    return f"{x:,.0f}".replace(",", ".") + " TL" if x is not None else "?"


def esc(s):
    return html.escape(s or "")


class Bot:
    def __init__(self, cfg_path=os.path.join(BASE, "config.yaml"), dry=False):
        with open(cfg_path, encoding="utf-8") as f:
            self.cfg = yaml.safe_load(f)
        self.dry = dry
        self.db = DB(os.path.join(BASE, "fiyatlar.db"))
        t = self.cfg["tarama"]
        self.fetch = Fetcher(delay=tuple(t.get("istek_arasi_saniye", [4, 9])),
                             respect_robots=t.get("robots_kontrol", True))
        self.aliases = all_store_aliases()
        tok = (self.cfg.get("telegram") or {}).get("token") or os.environ.get("TELEGRAM_TOKEN", "")
        self.tg = Telegram(tok, self.db, (self.cfg.get("telegram") or {}).get("chat_id")) if tok and not dry else None
        self.scan_lock = threading.Lock()
        self.backoff = {}
        self.last_scan = {}

    # ---------------- ayarlar ----------------
    def setting(self, key, default):
        v = self.db.get("s_" + key)
        if v is None:
            return default
        return type(default)(v) if not isinstance(default, bool) else v == "True"

    @property
    def min_pct(self):
        return self.setting("min_pct", float(self.cfg["bildirim"]["min_dusus_yuzde"]))

    @property
    def min_tl(self):
        return self.setting("min_tl", float(self.cfg["bildirim"]["min_dusus_tl"]))

    @property
    def paused(self):
        return self.setting("paused", False)

    def enabled_stores(self):
        off = set(self.cfg["tarama"].get("kapali_magazalar") or [])
        return {k: v for k, v in STORES.items() if k not in off}

    # ---------------- tarama ----------------
    def keep(self, cat, item):
        c = self.cfg["kategoriler"][cat]
        if item["price"] < c.get("min_fiyat", 0):
            return False
        if has_word(item["title"], c.get("haric", [])):
            return False
        slugs = c.get("akakce_kategori")
        if slugs and "akakce.com" in item["url"]:
            m = re.search(r"akakce\.com/([a-z0-9-]+)/en-ucuz", item["url"])
            if m and m.group(1) not in slugs:
                return False
        return True

    def ext_id(self, source, url):
        m = re.search(r",(\d+)\.html", url) if source == "akakce" else None
        return m.group(1) if m else url.split("?")[0]

    def scan_query(self, source_key, src, cat, query, page=1):
        url = src["search"].format(q=quote_plus(query), p=page)
        page_html = self.fetch.get(url)
        items = parse_listing(page_html, url, src["product_re"])
        kept = [i for i in items if self.keep(cat, i)]
        alerts = []
        for it in kept:
            pid, prev = self.db.upsert(source_key, self.ext_id(source_key, it["url"]), it["title"],
                                       it["url"], cat, it["price"])
            a = self.check_drop(pid, prev, it["price"])
            if a:
                alerts.append((source_key, cat, it, a))
        return len(items), alerts

    def scan_source(self, source_key, src, jobs):
        """jobs: [(kategori, sorgu, sayfa)] — tek kaynak sırayla (siteye nazik)."""
        total, errors, alerts = 0, [], []
        for cat, query, page in jobs:
            try:
                n, a = self.scan_query(source_key, src, cat, query, page)
                total += n
                alerts += a
            except RobotsBlocked:
                self.db.health_set(source_key, False, 0, "robots.txt izin vermiyor")
                return alerts
            except Blocked as e:
                # Siteyi zorlamıyoruz: bu turu bırak, bekleme süresini uzat
                self.backoff[source_key] = min(self.backoff.get(source_key, 1) * 2, 16)
                self.db.health_set(source_key, False, total, f"{e} · {self.backoff[source_key]}x yavaşlatıldı")
                log.warning("%s engelledi, tur bırakıldı (yavaşlatma %sx)", source_key, self.backoff[source_key])
                return alerts
            except Exception as e:
                errors.append(f"{query}: {e}")
                log.warning("%s '%s' hata: %s", source_key, query, e)
        ok = total > 0
        if ok:
            self.backoff[source_key] = 1
        self.db.health_set(source_key, ok, total, "; ".join(errors[:2]) if errors else ("" if ok else "ürün bulunamadı"))
        return alerts

    def run_cycle(self, akakce=True, stores=True):
        if not self.scan_lock.acquire(blocking=False):
            return
        try:
            cats = self.cfg["kategoriler"]
            work = {}
            if akakce:
                pages = int(self.cfg["tarama"].get("akakce_sayfa", 1))
                work["akakce"] = (AGGREGATORS["akakce"], [(c, q, p) for c in cats for q in cats[c]["akakce"]
                                                         for p in range(1, pages + 1)])
            if stores:
                for k, s in self.enabled_stores().items():
                    work[k] = (s, [(c, q, 1) for c in cats for q in cats[c].get("magaza", [])])
            log.info("Tarama başladı: %s", ", ".join(work))
            with ThreadPoolExecutor(max_workers=max(1, len(work))) as ex:
                futs = [ex.submit(self.scan_source, k, s, j) for k, (s, j) in work.items()]
                alerts = [a for f in futs for a in f.result()]
            uniq = []
            for a in sorted(alerts, key=lambda x: x[2]["price"]):
                if not any(u[1] == a[1] and same_product(u[2]["title"], a[2]["title"]) for u in uniq):
                    uniq.append(a)
            log.info("Tarama bitti: %d fırsat (%d tekil)", len(alerts), len(uniq))
            for a in uniq:
                self.notify(*a)
        finally:
            self.scan_lock.release()

    # ---------------- düşüş kontrolü ----------------
    def check_drop(self, pid, prev, price):
        if prev is None or price >= prev:
            return None
        row = self.db.q("SELECT first_seen FROM products WHERE id=?", (pid,), one=True)
        age_h = (time.time() - row["first_seen"]) / 3600 if row else 0
        if age_h < self.cfg["bildirim"].get("isinma_saat", 6):
            return None  # yeni takip edilen ürün: önce fiyatını öğren
        base = self.db.baseline(pid, prev) or prev
        drop = base - price
        pct = drop / base * 100
        if pct < self.min_pct or drop < self.min_tl:
            return None
        last = self.db.last_alert(pid)
        wait = self.cfg["bildirim"].get("tekrar_bekleme_saat", 12) * 3600
        if last and time.time() - last["ts"] < wait and price > last["price"] * 0.98:
            return None
        low = self.db.low30(pid)
        self.db.add_alert(pid, price)
        return {"base": base, "drop": drop, "pct": pct,
                "low30": age_h >= 24 * 7 and (low is None or price <= low), "age_d": age_h / 24}

    # ---------------- bildirim ----------------
    def compare(self, cat, title, exclude_url):
        """Diğer kaynaklarda aynı ürün (DB'den)."""
        out = []
        for r in self.db.recent_in_category(cat):
            if r["url"] != exclude_url and same_product(title, r["title"]):
                name = AGGREGATORS.get(r["source"], STORES.get(r["source"], {})).get("name", r["source"])
                out.append((name if r["source"] != "akakce" else "Akakçe", r["last_price"], r["url"]))
        return out

    def notify(self, source_key, cat, it, a):
        src_name = (AGGREGATORS.get(source_key) or STORES.get(source_key))["name"]
        lines = [f"🔻 <b>FİYAT DÜŞTÜ</b> · {esc(self.cfg['kategoriler'][cat]['ad'])}",
                 f"<b>{esc(it['title'])}</b>",
                 f"💰 {tl(a['base'])} → <b>{tl(it['price'])}</b>  (−%{a['pct']:.1f} · −{tl(a['drop'])})"]
        if a["low30"]:
            lines.append(f"📉 Son {min(30, int(a['age_d']))} günün en düşük fiyatı")
        if a["pct"] >= 60:
            lines.append("⚠️ Çok büyük düşüş: hatalı fiyat ya da 2. el satıcı olabilir, kontrol et")
        offers = []
        if source_key == "akakce":
            try:
                offers = [(s, p, None) for s, p in parse_offers(self.fetch.get(it["url"]), self.aliases)]
            except Exception as e:
                log.info("Akakçe ürün sayfası alınamadı: %s", e)
        else:
            offers = [(src_name, it["price"], it["url"])]
        offers += [o for o in self.compare(cat, it["title"], it["url"]) if o[0] != "Akakçe" or source_key != "akakce"]
        best = {}
        for s, p, u in offers:
            if s and p and (s not in best or p < best[s][0]):
                best[s] = (p, u)
        ranked = sorted(best.items(), key=lambda x: x[1][0])[:5]
        tol = 1 - self.cfg["bildirim"].get("en_ucuz_tolerans_yuzde", 3) / 100
        if ranked and ranked[0][1][0] < it["price"] * tol:
            log.info("Atlandı (başka yerde daha ucuz): %s %s < %s", it["title"], ranked[0][1][0], it["price"])
            return
        if ranked:
            lines.append("")
            medals = ["🏆", "2.", "3.", "4.", "5."]
            for i, (s, (p, u)) in enumerate(ranked):
                name = f'<a href="{esc(u)}">{esc(s)}</a>' if u else esc(s)
                lines.append(f"{medals[i]} {name} — {tl(p)}")
        else:
            lines.append(f"\n🏆 En ucuz ({src_name}) — {tl(it['price'])}")
        lines.append(f'\n🔗 <a href="{esc(it["url"])}">{esc(src_name)} sayfasını aç</a>')
        self.send("\n".join(lines))

    def quiet_now(self):
        q = self.cfg["bildirim"].get("sessiz_saatler") or []
        if len(q) != 2:
            return False
        h = datetime.now().hour
        return q[0] <= h < q[1] if q[0] < q[1] else (h >= q[0] or h < q[1])

    def send(self, text):
        if self.dry or not self.tg:
            print("\n" + re.sub(r"<[^>]+>", "", text) + "\n" + "-" * 40)
            return
        if self.quiet_now():
            self.db.enqueue(text)
        else:
            self.tg.send_deal(text)

    def flush_queue(self):
        if self.tg and not self.quiet_now():
            msgs = self.db.dequeue_all()
            if msgs:
                self.tg.send_deal(f"🌅 Gece biriken {len(msgs)} fırsat:")
                for m in msgs:
                    self.tg.send_deal(m)

    # ---------------- Telegram komutları ----------------
    def register_commands(self):
        tg = self.tg

        @tg.command("start")
        def _start(arg):
            return ("👋 İndirim botu hazır!\n\nFiyat düştüğünde buraya yazacağım.\n\n" + _help(""))

        @tg.command("yardim")
        def _help(arg):
            return ("<b>Komutlar</b>\n/durum – kaynaklar ve son tarama\n/ara iphone 16 – en ucuz nerede\n"
                    "/esik 7 500 – en az %7 ve 500 TL düşüşte haber ver\n/tara – şimdi tara\n"
                    "/magazalar – takip edilen siteler\n/kanal – fırsat kanalı ayarı\n/duraklat · /devam")

        @tg.command("durum")
        def _status(arg):
            c = self.db.counts()
            lines = [f"<b>Durum</b> {'⏸ duraklatıldı' if self.paused else '▶️ çalışıyor'}",
                     "Akakçe üzerinden: n11, Trendyol, Pazarama, idefix, Çiçeksepeti ve yüzlerce mağaza",
                     f"Ürün: {c['p']} · fiyat kaydı: {c['pr']} · bildirim: {c['a']}",
                     f"Eşik: %{self.min_pct:g} ve {tl(self.min_tl)}", ""]
            off = set(self.cfg["tarama"].get("kapali_magazalar") or [])
            for h in self.db.health_all():
                if h["source"] in off:
                    continue
                ago = int((time.time() - h["ts"]) / 60)
                name = (AGGREGATORS.get(h["source"]) or STORES.get(h["source"]) or {}).get("name", h["source"])
                lines.append(f"{'✅' if h['ok'] else '❌'} {name}: {h['items']} ürün, {ago} dk önce"
                             + (f" ({esc(h['error'][:60])})" if h["error"] and not h["ok"] else ""))
            return "\n".join(lines)

        @tg.command("ara")
        def _search(arg):
            if not arg:
                return "Örnek: /ara iphone 16 128"
            words = norm(arg).split()
            rows = [r for r in self.db.search([]) if all(w in norm(r["title"]) for w in words)]
            if not rows:
                return "Bulamadım. Ürün henüz taranmadıysa birkaç saat sonra tekrar dene."
            rows.sort(key=lambda r: r["last_price"])
            lines = [f"🔎 <b>{esc(arg)}</b> — en ucuzlar:"]
            for r in rows[:8]:
                name = (AGGREGATORS.get(r["source"]) or STORES.get(r["source"]) or {}).get("name", r["source"])
                lines.append(f'• {tl(r["last_price"])} · <a href="{esc(r["url"])}">{esc(r["title"][:60])}</a> ({name})')
            return "\n".join(lines)

        @tg.command("esik")
        def _threshold(arg):
            parts = arg.replace("%", "").split()
            if not parts:
                return f"Şu an: %{self.min_pct:g} ve {tl(self.min_tl)}. Örnek: /esik 7 500"
            self.db.set("s_min_pct", float(parts[0]))
            if len(parts) > 1:
                self.db.set("s_min_tl", float(parts[1]))
            return f"✅ Yeni eşik: %{self.min_pct:g} ve {tl(self.min_tl)}"

        @tg.command("duraklat")
        def _pause(arg):
            self.db.set("s_paused", True)
            return "⏸ Duraklatıldı. /devam ile aç."

        @tg.command("devam")
        def _resume(arg):
            self.db.set("s_paused", False)
            return "▶️ Devam ediyor."

        @tg.command("tara")
        def _scan(arg):
            if self.scan_lock.locked():
                return "Zaten tarıyorum, biraz bekle."
            threading.Thread(target=self.run_cycle, daemon=True).start()
            return "🔄 Tarama başladı (birkaç dakika sürer)."

        @tg.command("kanal")
        def _channel(arg):
            if tg.channel_id:
                return (f"📢 Bağlı kanal: <b>{esc(self.db.get('channel_title', ''))}</b>\n"
                        "Kaldırmak için: /kanal_kaldir")
            return ("Kanal bağlı değil.\n1) Telegram'da kanal aç\n2) Bu botu kanala yönetici ekle "
                    "(mesaj gönderme izni)\n3) Kanala <code>/bagla</code> yaz")

        @tg.command("kanal_kaldir")
        def _channel_off(arg):
            self.db.set("channel_id", "")
            return "Kanal bağlantısı kaldırıldı. Fırsatlar yine sana özelden gelecek."

        @tg.command("magazalar")
        def _stores(arg):
            off = set(self.cfg["tarama"].get("kapali_magazalar") or [])
            lines = ["<b>Doğrudan taranan</b>"]
            lines += [f"• {s['name']}" + (" (kapalı)" if k in off else "") for k, s in STORES.items()]
            lines.append("\n<b>Akakçe üzerinden</b> (yukarıdakiler dahil yüzlerce mağaza)")
            lines.append(", ".join(n for n, _ in OTHER_STORES.values()))
            return "\n".join(lines)

    # ---------------- ana döngü ----------------
    def run_forever(self):
        if not self.tg:
            sys.exit("config.yaml içinde telegram.token boş. install.sh'yi tekrar çalıştır.")
        self.register_commands()
        self.tg.start()
        if self.tg.chat_id:
            self.tg.send("✅ İndirim botu başladı. /yardim")
        t = self.cfg["tarama"]
        ak_every = t.get("akakce_aralik_dakika", 60) * 60
        st_every = t.get("magaza_aralik_dakika", 360) * 60
        last_ak = last_st = 0
        while True:
            now = time.time()
            self.flush_queue()
            if not self.paused:
                do_ak = now - last_ak >= ak_every * self.backoff.get("akakce", 1)
                do_st = now - last_st >= st_every
                if do_ak or do_st:
                    try:
                        self.run_cycle(akakce=do_ak, stores=do_st)
                    except Exception:
                        log.exception("tarama hatası")
                    last_ak = now if do_ak else last_ak
                    last_st = now if do_st else last_st
            time.sleep(30)

    def self_test(self):
        print("Her kaynak için tek arama deneniyor (1-2 dk sürer)...\n")
        srcs = {"akakce": AGGREGATORS["akakce"], **self.enabled_stores()}

        def one(k, s):
            try:
                url = s["search"].format(q=quote_plus("iphone 16"), p=1)
                items = parse_listing(self.fetch.get(url), url, s["product_re"])
                ex = items[0] if items else None
                return k, s["name"], len(items), (f"{ex['title'][:45]} = {tl(ex['price'])}" if ex else "ürün bulunamadı")
            except RobotsBlocked:
                return k, s["name"], 0, "robots.txt izin vermiyor → Akakçe üzerinden takip"
            except Exception as e:
                return k, s["name"], 0, f"HATA {e}"

        with ThreadPoolExecutor(max_workers=len(srcs)) as ex:
            res = list(ex.map(lambda kv: one(*kv), srcs.items()))
        for k, name, n, info in res:
            print(f"{'✅' if n else '❌'} {name:<18} {n:>3} ürün  {info}")
        bad = [k for k, _, n, _ in res if not n and k != "akakce"]
        if bad:
            print(f"\nÇalışmayanları kapatmak için config.yaml → kapali_magazalar: {bad}")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "run"
    if mode == "test":
        Bot(dry=True).self_test()
    elif mode == "once":
        Bot(dry=True).run_cycle()
    else:
        Bot().run_forever()
