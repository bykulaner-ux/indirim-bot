"""Siteye nazik ve gerçek tarayıcı gibi istek atan modül."""
import random
import threading
import time
import logging
from urllib.parse import urlparse
from urllib import robotparser

log = logging.getLogger("fetch")

try:
    from curl_cffi import requests as cffi_requests  # Chrome TLS parmak izi taklidi
    HAVE_CFFI = True
except Exception:  # pragma: no cover
    import requests as cffi_requests
    HAVE_CFFI = False

HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.6",
}


class FetchError(Exception):
    pass


class RobotsBlocked(FetchError):
    pass


class Blocked(FetchError):
    """403/429: site bizi geçici olarak engelledi."""
    pass


class Fetcher:
    def __init__(self, delay=(4, 9), respect_robots=True, timeout=25):
        self.delay = delay
        self.respect_robots = respect_robots
        self.timeout = timeout
        self._local = threading.local()
        self._locks = {}
        self._last = {}
        self._robots = {}
        self._glock = threading.Lock()

    def _session(self):
        s = getattr(self._local, "s", None)
        if s is None:
            if HAVE_CFFI:
                s = cffi_requests.Session(impersonate="chrome")
            else:
                s = cffi_requests.Session()
                s.headers["User-Agent"] = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                           "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
            s.headers.update(HEADERS)
            self._local.s = s
        return s

    def _domain_lock(self, domain):
        with self._glock:
            if domain not in self._locks:
                self._locks[domain] = threading.Lock()
            return self._locks[domain]

    def _wait_turn(self, domain):
        last = self._last.get(domain, 0)
        gap = random.uniform(*self.delay)
        wait = last + gap - time.time()
        if wait > 0:
            time.sleep(wait)

    def allowed(self, url):
        if not self.respect_robots:
            return True
        p = urlparse(url)
        key = f"{p.scheme}://{p.netloc}"
        cached = self._robots.get(key)
        if cached is None or time.time() - cached[1] > 12 * 3600:
            rp = robotparser.RobotFileParser()
            try:
                r = self._session().get(key + "/robots.txt", timeout=self.timeout)
            except Exception as e:
                raise FetchError(f"bağlanılamadı: {str(e)[:80]}")
            if r.status_code in (401, 403, 429):
                # Bot koruması: robots yasağı değil, IP geçici engellenmiş olabilir
                raise Blocked(f"site erişimi engelledi (HTTP {r.status_code}), sonra tekrar denenecek")
            if r.status_code >= 400:
                rp.allow_all = True
            else:
                rp.parse(r.text.splitlines())
            cached = (rp, time.time())
            self._robots[key] = cached
        return cached[0].can_fetch("*", url)

    def get(self, url, retries=2):
        if not self.allowed(url):
            raise RobotsBlocked(f"robots.txt izin vermiyor: {url}")
        domain = urlparse(url).netloc
        with self._domain_lock(domain):
            err = None
            for attempt in range(retries + 1):
                self._wait_turn(domain)
                try:
                    r = self._session().get(url, timeout=self.timeout, allow_redirects=True)
                    self._last[domain] = time.time()
                    if r.status_code == 200 and len(r.text) > 500:
                        return r.text
                    if r.status_code in (403, 429):
                        raise Blocked(f"site erişimi engelledi (HTTP {r.status_code})")
                    err = FetchError(f"HTTP {r.status_code}")
                except Blocked:
                    self._last[domain] = time.time()
                    raise
                except Exception as e:
                    self._last[domain] = time.time()
                    err = FetchError(str(e)[:150])
            raise err
