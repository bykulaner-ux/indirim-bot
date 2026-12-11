"""Türkiye'de teknoloji ürünü satan siteler.

search: arama sayfası şablonu ({q} = aranan kelime, {p} = sayfa no). None ise
        mağaza doğrudan taranmaz, fiyatları Akakçe üzerinden gelir.
product_re: arama sayfasındaki ürün linklerini tanıyan regex.
aliases: Akakçe ürün sayfasında mağaza adını tanımak için.
"""

AGGREGATORS = {
    "akakce": {
        "name": "Akakçe",
        "domain": "www.akakce.com",
        "search": "https://www.akakce.com/arama/?q={q}&p={p}",
        "product_re": r"akakce\.com/[a-z0-9-]+/en-ucuz-[a-z0-9-]+-fiyati,\d+\.html",
        "note": "Ana kaynak: yüzlerce mağazanın fiyatını tek yerde toplar",
    },
}

# Doğrudan taranabilecek mağazalar (robots.txt izin veriyorsa)
STORES = {
    "mediamarkt": {
        "name": "MediaMarkt", "domain": "www.mediamarkt.com.tr",
        "search": "https://www.mediamarkt.com.tr/tr/search.html?query={q}&page={p}",
        "product_re": r"/tr/product/_[a-z0-9-]+-\d+\.html",
        "aliases": ["mediamarkt", "media markt"],
    },
    "n11": {
        "name": "n11", "domain": "www.n11.com",
        "search": "https://www.n11.com/arama?q={q}&pg={p}",
        "product_re": r"n11\.com/urun/[a-z0-9-]+-\d+",
        "aliases": ["n11"],
    },
    "trendyol": {
        "name": "Trendyol", "domain": "www.trendyol.com",
        "search": "https://www.trendyol.com/sr?q={q}&pi={p}",
        "product_re": r"-p-\d+",
        "aliases": ["trendyol"],
    },
    "hepsiburada": {
        "name": "Hepsiburada", "domain": "www.hepsiburada.com",
        "search": "https://www.hepsiburada.com/ara?q={q}&sayfa={p}",
        "product_re": r"-p(m)?-[A-Z0-9]{6,}",
        "aliases": ["hepsiburada"],
    },
    "amazon": {
        "name": "Amazon TR", "domain": "www.amazon.com.tr",
        "search": "https://www.amazon.com.tr/s?k={q}&page={p}",
        "product_re": r"/dp/[A-Z0-9]{10}",
        "aliases": ["amazon"],
    },
    "teknosa": {
        "name": "Teknosa", "domain": "www.teknosa.com",
        "search": "https://www.teknosa.com/arama/?s={q}&page={p}",
        "product_re": r"teknosa\.com/[a-z0-9-]+-p-\d+",
        "aliases": ["teknosa"],
    },
    "vatan": {
        "name": "Vatan Bilgisayar", "domain": "www.vatanbilgisayar.com",
        "search": "https://www.vatanbilgisayar.com/arama/{q}/?page={p}",
        "product_re": r"vatanbilgisayar\.com/[a-z0-9-]{15,}\.html",
        "aliases": ["vatan"],
    },
    "pazarama": {
        "name": "Pazarama", "domain": "www.pazarama.com",
        "search": "https://www.pazarama.com/arama?q={q}&sayfa={p}",
        "product_re": r"pazarama\.com/[a-z0-9-]+-p-\d+",
        "aliases": ["pazarama"],
    },
    "pttavm": {
        "name": "PttAVM", "domain": "www.pttavm.com",
        "search": "https://www.pttavm.com/arama?q={q}&page={p}",
        "product_re": r"pttavm\.com/[a-z0-9-]+-p-\d+",
        "aliases": ["pttavm", "ptt avm"],
    },
    "ciceksepeti": {
        "name": "Çiçeksepeti", "domain": "www.ciceksepeti.com",
        "search": "https://www.ciceksepeti.com/arama?query={q}&page={p}",
        "product_re": r"ciceksepeti\.com/[a-z0-9-]+-kc\w+",
        "aliases": ["çiçeksepeti", "ciceksepeti", "çiçek sepeti"],
    },
    "idefix": {
        "name": "idefix", "domain": "www.idefix.com",
        "search": "https://www.idefix.com/arama?q={q}&sayfa={p}",
        "product_re": r"idefix\.com/[a-z0-9-]+-p-\d+",
        "aliases": ["idefix"],
    },
    "itopya": {
        "name": "İtopya", "domain": "www.itopya.com",
        "search": "https://www.itopya.com/arama/?q={q}&pg={p}",
        "product_re": r"itopya\.com/[a-z0-9-]+_u\d+",
        "aliases": ["itopya", "i̇topya"],
    },
    "incehesap": {
        "name": "İncehesap", "domain": "www.incehesap.com",
        "search": "https://www.incehesap.com/q/{q}/?sayfa={p}",
        "product_re": r"incehesap\.com/[a-z0-9-]+-fiyati-\d+",
        "aliases": ["incehesap", "i̇ncehesap"],
    },
}

# Doğrudan taranmayan ama Akakçe sonuçlarında tanınan mağazalar
OTHER_STORES = {
    "turkcell": ("Turkcell Pasaj", ["turkcell", "pasaj"]),
    "troy": ("Troy (Apple Premium)", ["troy"]),
    "gurgencler": ("Gürgençler", ["gürgençler", "gurgencler"]),
    "apple": ("Apple Türkiye", ["apple store", "apple.com"]),
    "samsung": ("Samsung Türkiye", ["samsung store", "samsung.com"]),
    "xiaomi": ("Xiaomi Türkiye", ["mi.com", "xiaomi store"]),
    "huawei": ("Huawei Türkiye", ["huawei store"]),
    "monster": ("Monster Notebook", ["monster"]),
    "casper": ("Casper", ["casper"]),
    "arcelik": ("Arçelik", ["arçelik", "arcelik"]),
    "beko": ("Beko", ["beko"]),
    "vestel": ("Vestel", ["vestel"]),
    "bosch": ("Bosch", ["bosch"]),
    "profilo": ("Profilo", ["profilo"]),
    "siemens": ("Siemens", ["siemens"]),
    "koctas": ("Koçtaş", ["koçtaş", "koctas"]),
    "evkur": ("Evkur", ["evkur"]),
    "gaming": ("Gaming.gen.tr", ["gaming.gen.tr"]),
    "sinerji": ("Sinerji", ["sinerji"]),
    "kliksa": ("Kliksa", ["kliksa"]),
    "tekzen": ("Tekzen", ["tekzen"]),
    "saatvesaat": ("Saat&Saat", ["saat&saat", "saatvesaat", "saat ve saat"]),
    "boyner": ("Boyner", ["boyner"]),
    "migros": ("Migros Hemen", ["migros"]),
    "a101": ("A101", ["a101"]),
    "bim": ("BİM", ["bim"]),
}


def all_store_aliases():
    """[(alias, görünen ad)] — uzun alias'lar önce (yanlış eşleşmeyi azaltır)."""
    out = []
    for s in STORES.values():
        for a in s["aliases"]:
            out.append((a, s["name"]))
    for name, aliases in OTHER_STORES.values():
        for a in aliases:
            out.append((a, name))
    out.sort(key=lambda x: -len(x[0]))
    return out
