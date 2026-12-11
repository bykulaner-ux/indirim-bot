"""Farklı mağazalardaki aynı ürünü eşleştirme."""
import re

TR = str.maketrans({"İ": "i", "I": "ı", "Ş": "ş", "Ğ": "ğ", "Ü": "ü", "Ö": "ö", "Ç": "ç"})
ASCII = str.maketrans({"ı": "i", "ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c"})

NOISE = set("""
akıllı akilli telefon cep telefonu cep telefon garantili türkiye turkiye apple tr distribütör distributor
ithalatçı ithalatci resmi orijinal yeni model inç inc ekran renk renkli siyah beyaz mavi kırmızı kirmizi
yeşil yesil mor pembe gri gümüş gumus altın altin gold silver black white blue titanyum titanium
laciverttaş lacivert natürel naturel çöl col doğal dogal uzay grisi space gray midnight starlight yıldız
ışığı gece yarısı açık koyu ve ile için the with and tu/a ll/a e/a
""".split())
NOISE_A = {n.translate(str.maketrans({"ı": "i", "ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c"})) for n in NOISE}


def norm(text):
    return (text or "").translate(TR).lower()


def tokens(title):
    t = norm(title).translate(ASCII)
    t = re.sub(r"\(.*?\)", " ", t)
    t = re.sub(r"(\d+)\s*(gb|tb)", r"\1\2", t)
    t = re.sub(r"(\d+)\s*(inc|inch|\")", r"\1", t)
    t = re.sub(r"[^a-z0-9+ ]", " ", t)
    words = [w for w in t.split() if len(w) > 1 and w not in NOISE_A]
    # Model kodlarını (myec3tu, sm-s921b...) at: harf+rakam karışık ve uzun
    words = [w for w in words if not (len(w) >= 6 and re.search(r"\d", w) and re.search(r"[a-z]", w)
                                      and not re.fullmatch(r"\d+(gb|tb)", w))]
    return set(words)


def same_product(a, b):
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return False
    na = {w for w in ta if re.search(r"\d", w)}
    nb = {w for w in tb if re.search(r"\d", w)}
    if na != nb:  # "iphone 16 128gb" ≠ "iphone 16 256gb"
        return False
    wa, wb = ta - na, tb - nb
    jac = len(wa & wb) / max(1, len(wa | wb))
    return jac >= 0.6


def has_word(title, words):
    t = " " + re.sub(r"[^\wçğıöşü]+", " ", norm(title)) + " "
    for w in words:
        if " " + norm(w) + " " in t:
            return True
    return False
