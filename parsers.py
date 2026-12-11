"""Sayfalardan ürün adı / fiyat / link çıkarır.

Site tasarımı değişince kırılmasın diye CSS sınıflarına değil şunlara dayanır:
  1) JSON-LD (schema.org Product / ItemList)
  2) __NEXT_DATA__ gibi gömülü JSON
  3) Ürün linki + yakınındaki "xx.xxx,xx TL" fiyat metni
"""
import json
import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

NUM = r"(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d{3,7}(?:,\d{1,2})?)"
PRICE_RES = [
    re.compile(r"₺\s*" + NUM),
    re.compile(NUM + r"\s*(?:TL|₺|TRY)\b", re.I),
    re.compile(NUM + r"\s*(?:TL|₺)"),
]
INSTALLMENT_BEFORE = re.compile(r"(aylık|taksit|\d+\s*[xX]\s*$|peşin fiyatına|kargo|puan|indirim\s*$|tasarruf)", re.I)
INSTALLMENT_AFTER = re.compile(r"^\s*[*]?\s*(?:[xX]\s*\d+|/\s*ay|['’]?\s*(?:den|dan)\s+başlayan|['’]?\s*(?:ye|ya|e|a)\s+(?:varan|kadar)|\d+\s*ay\b|taksit|indirim|tasarruf|kazan|puan|takas|hediye)", re.I)


def _clean(text):
    text = text.replace("*", " ").replace("\xa0", " ")
    text = re.sub(r"\s*,\s*", ",", text)
    return re.sub(r"\s+", " ", text)


def to_float(num):
    if isinstance(num, (int, float)):
        return float(num)
    s = str(num).strip().replace("₺", "").replace("TL", "").strip()
    if not s:
        return None
    if "," in s:  # Türk formatı: 1.234,56
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):  # 79.999
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def prices_in_text(text):
    """Metindeki fiyatlar (taksit/kargo/indirim tutarı gibi olanlar hariç)."""
    text = _clean(text)
    found = {}
    for rx in PRICE_RES:
        for m in rx.finditer(text):
            before = text[max(0, m.start() - 22):m.start()]
            after = text[m.end():m.end() + 16]
            if INSTALLMENT_BEFORE.search(before) or INSTALLMENT_AFTER.search(after):
                continue
            v = to_float(m.group(1))
            if v and v >= 50:
                found[m.start(1)] = v
    return [found[k] for k in sorted(found)]


# ---------- JSON-LD / gömülü JSON ----------

def _iter_json(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _iter_json(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _iter_json(v)


def _offer_price(offers):
    if isinstance(offers, list):
        ps = [_offer_price(o) for o in offers]
        ps = [p for p in ps if p]
        return min(ps) if ps else None
    if isinstance(offers, dict):
        for k in ("price", "lowPrice"):
            if offers.get(k) not in (None, ""):
                return to_float(offers[k])
    return None


def from_jsonld(soup, base_url):
    items = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or tag.get_text() or "")
        except Exception:
            continue
        for d in _iter_json(data):
            t = d.get("@type")
            t = t if isinstance(t, str) else (t[0] if isinstance(t, list) and t else "")
            if t == "Product" and d.get("name"):
                p = _offer_price(d.get("offers"))
                offers = d.get("offers")
                url = d.get("url") or (offers.get("url") if isinstance(offers, dict) else None)
                if p:
                    items.append({"title": d["name"], "price": p,
                                  "url": urljoin(base_url, url) if url else None})
    return items


TITLE_KEYS = ("name", "title", "productName", "displayName")
PRICE_KEYS = ("finalPrice", "discountedPrice", "sellingPrice", "salePrice", "price",
              "minPrice", "lowestPrice", "currentPrice")
URL_KEYS = ("url", "link", "productUrl", "href", "slug")


def from_embedded_json(soup, base_url, product_re):
    """__NEXT_DATA__ ve benzeri script JSON'larında ürün sözlüklerini bulur."""
    items = []
    rx = re.compile(product_re) if product_re else None
    for tag in soup.find_all("script"):
        txt = tag.string or ""
        if len(txt) < 200 or ("price" not in txt.lower()):
            continue
        txt = txt.strip()
        if tag.get("id") != "__NEXT_DATA__" and tag.get("type") not in ("application/json",):
            m = re.search(r"=\s*(\{.*\})\s*;?\s*$", txt, re.S)
            if not m:
                continue
            txt = m.group(1)
        try:
            data = json.loads(txt)
        except Exception:
            continue
        for d in _iter_json(data):
            title = next((d[k] for k in TITLE_KEYS if isinstance(d.get(k), str) and len(d[k]) > 8), None)
            if not title:
                continue
            price = None
            for k in PRICE_KEYS:
                v = d.get(k)
                if isinstance(v, dict):
                    v = next((v[x] for x in ("value", "amount", "sellingPrice", "discountedPrice") if x in v), None)
                v = to_float(v) if isinstance(v, (int, float, str)) else None
                if v and v >= 50:
                    price = v if price is None else min(price, v)
            url = next((d[k] for k in URL_KEYS if isinstance(d.get(k), str)), None)
            if not price or not url:
                continue
            full = urljoin(base_url, url)
            if rx and not rx.search(full):
                continue
            items.append({"title": title, "price": price, "url": full})
    return items


# ---------- HTML kart sezgisi ----------

BAD_TITLE = re.compile(r"görüntüleniyor|sepete ekle|favorilere|karşılaştır|incele|tükendi|kargo", re.I)


def from_cards(soup, base_url, product_re):
    rx = re.compile(product_re)
    anchors = {}
    for a in soup.find_all("a", href=True):
        full = urljoin(base_url, a["href"]).split("#")[0]
        if rx.search(full):
            anchors.setdefault(full.split("?")[0], []).append(a)
    items = []
    for url, alist in anchors.items():
        a = alist[0]
        node, card = a, None
        for _ in range(7):
            node = node.parent
            if node is None or node.name in ("body", "html"):
                break
            links = {urljoin(base_url, x["href"]).split("?")[0].split("#")[0]
                     for x in node.find_all("a", href=True)}
            links = {l for l in links if rx.search(l)}
            if len(links) > 1:
                break
            if prices_in_text(node.get_text(" ")):
                card = node
                break
        if card is None:
            continue
        title_candidates = []
        for x in alist:
            title_candidates += [x.get("title") or "", x.get_text(" ", strip=True)]
        for h in card.find_all(["h2", "h3", "h4", "p"]):
            if h.find("a") is None or h.find_parent("a"):
                title_candidates.append(h.get_text(" ", strip=True))

        def ok(t):
            return 8 <= len(t) <= 220 and not prices_in_text(t) and not BAD_TITLE.search(t)
        title_candidates = [re.sub(r"\s+", " ", t).strip() for t in title_candidates]
        title_candidates = [t for t in title_candidates if ok(t)]
        if not title_candidates:
            alts = [re.sub(r"\s+", " ", img.get("alt") or "").strip() for img in card.find_all("img")]
            title_candidates = [t for t in alts if ok(t)]
        if not title_candidates:
            continue
        title = max(title_candidates, key=len)
        price = min(prices_in_text(card.get_text(" ")))
        items.append({"title": title, "price": price, "url": url})
    return items


def parse_listing(html, base_url, product_re):
    soup = BeautifulSoup(html, "lxml")
    rx = re.compile(product_re)
    merged = {}
    for src in ([i for i in from_jsonld(soup, base_url) if i["url"] and rx.search(i["url"])],
                from_embedded_json(soup, base_url, product_re),
                from_cards(soup, base_url, product_re)):
        for it in src:
            key = it["url"].split("?")[0]
            if key not in merged:
                merged[key] = it
    return list(merged.values())


# ---------- Akakçe ürün sayfası: mağaza bazında fiyatlar ----------

def parse_offers(html, store_aliases):
    """[(mağaza, fiyat)] en ucuzdan pahalıya."""
    soup = BeautifulSoup(html, "lxml")
    offers = {}

    def add(store, price):
        if store and price and (store not in offers or price < offers[store]):
            offers[store] = price

    def match_store(text):
        t = text.lower()
        for alias, name in store_aliases:
            if re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", t):
                return name
        return None

    ld = []
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            ld.append(json.loads(s.string or ""))
        except Exception:
            pass
    for d in _iter_json(ld):
        if d.get("@type") == "Offer":
            seller = d.get("seller") or {}
            name = seller.get("name") if isinstance(seller, dict) else None
            add(match_store(name or "") or name, to_float(d.get("price")))

    for row in soup.find_all(["li", "tr"]):
        txt = row.get_text(" ")
        ps = prices_in_text(txt)
        if not ps or len(txt) > 600:
            continue
        hints = [img.get("alt") or img.get("title") or "" for img in row.find_all("img")]
        hints += [a.get("title") or "" for a in row.find_all("a")]
        hints.append(txt)
        store = None
        for h in hints:
            store = match_store(h)
            if store:
                break
        if not store:
            alt = next((h for h in hints[:-1] if 2 <= len(h) <= 40), None)
            store = alt
        add(store, min(ps))
    return sorted(offers.items(), key=lambda x: x[1])
