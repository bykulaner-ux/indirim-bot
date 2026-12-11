import logging
import threading
import time

try:
    from curl_cffi import requests
except Exception:  # pragma: no cover
    import requests

log = logging.getLogger("telegram")


class Telegram:
    def __init__(self, token, db, chat_id=""):
        self.token = token
        self.db = db
        self.api = f"https://api.telegram.org/bot{token}/"
        self.chat_id = str(chat_id or db.get("chat_id", "") or "")
        self.handlers = {}

    def call(self, method, **params):
        try:
            r = requests.post(self.api + method, json=params, timeout=40)
            return r.json()
        except Exception as e:
            log.warning("Telegram %s hatası: %s", method, e)
            return {}

    def send(self, text, chat_id=None):
        cid = chat_id or self.chat_id
        if not cid:
            log.info("chat_id yok, mesaj atlanıyor (bota /start yaz)")
            return
        for i in range(0, len(text), 3900):
            self.call("sendMessage", chat_id=cid, text=text[i:i + 3900], parse_mode="HTML",
                      disable_web_page_preview=True)
            time.sleep(0.4)

    @property
    def channel_id(self):
        return self.db.get("channel_id", "") or ""

    def handle_channel_post(self, post):
        text = (post.get("text") or "").strip().lower()
        chat = post.get("chat") or {}
        cid, title = str(chat.get("id", "")), chat.get("title", "kanal")
        if not text.startswith("/bagla"):
            return
        if self.channel_id and self.channel_id != cid:
            self.send("Bu bot zaten başka bir kanala bağlı. 🔒", chat_id=cid)
            return
        self.db.set("channel_id", cid)
        self.db.set("channel_title", title)
        self.send("✅ Kanal bağlandı! Fiyat düşüşleri artık burada paylaşılacak.", chat_id=cid)
        if self.chat_id:
            self.send(f"📢 <b>{title}</b> kanalı bağlandı. Fırsatlar artık oraya gidiyor.\n"
                      "Kaldırmak için: /kanal_kaldir")

    def send_deal(self, text):
        """Fırsat mesajı: kanal bağlıysa kanala, değilse sahibine."""
        self.send(text, chat_id=self.channel_id or None)

    def command(self, name):
        def deco(fn):
            self.handlers[name] = fn
            return fn
        return deco

    def poll_forever(self):
        offset = int(self.db.get("tg_offset", 0) or 0)
        while True:
            res = self.call("getUpdates", offset=offset, timeout=30)
            for u in res.get("result", []):
                offset = u["update_id"] + 1
                self.db.set("tg_offset", offset)
                cpost = u.get("channel_post")
                if cpost:
                    self.handle_channel_post(cpost)
                    continue
                msg = u.get("message") or {}
                text = (msg.get("text") or "").strip()
                cid = str((msg.get("chat") or {}).get("id", ""))
                if not text.startswith("/") or not cid:
                    continue
                if not self.chat_id and text.startswith("/start"):
                    self.chat_id = cid
                    self.db.set("chat_id", cid)
                if cid != self.chat_id:
                    self.send("Bu bot özel. 🔒", chat_id=cid)
                    continue
                cmd, _, arg = text[1:].partition(" ")
                cmd = cmd.split("@")[0].lower()
                fn = self.handlers.get(cmd) or self.handlers.get("yardim")
                try:
                    out = fn(arg.strip())
                    if out:
                        self.send(out)
                except Exception as e:
                    log.exception("komut hatası")
                    self.send(f"⚠️ Hata: {e}")
            if not res:
                time.sleep(5)

    def start(self):
        threading.Thread(target=self.poll_forever, daemon=True).start()
