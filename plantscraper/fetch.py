"""HTTP fetching with retries, politeness delay, robots.txt and optional JS rendering."""
import gzip
import time
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import __version__

USER_AGENT = f"PlantScraper/{__version__} (+educational project)"


class Fetcher:
    def __init__(self, delay=1.0, render=False, respect_robots=True, timeout=20):
        # render=False: HTTP only; render=True: browser only; render="auto": HTTP first,
        # then browser fallback when the response looks like an empty JavaScript shell.
        self.delay, self.render, self.timeout = delay, render, timeout
        self.respect_robots = respect_robots
        self._last = 0.0
        self._robots = {}
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        retry = Retry(total=3, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504))
        self.session.mount("http://", HTTPAdapter(max_retries=retry))
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        self._pw = self._browser = None
        self._render_unavailable = None  # reason string once the browser fallback is known to be unusable

    def allowed(self, url):
        if not self.respect_robots:
            return True
        p = urlparse(url)
        root = f"{p.scheme}://{p.netloc}"
        if root not in self._robots:
            rp = RobotFileParser()
            try:
                r = self.session.get(root + "/robots.txt", timeout=self.timeout)
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except requests.RequestException:
                rp.parse([])
            self._robots[root] = rp
        return self._robots[root].can_fetch(USER_AGENT, url)

    def _wait(self):
        gap = self.delay - (time.time() - self._last)
        if gap > 0:
            time.sleep(gap)
        self._last = time.time()

    def get(self, url):
        """Return page HTML, or None if disallowed / failed."""
        if not self.allowed(url):
            return None
        self._wait()
        try:
            if self.render is True:
                return self._get_rendered(url)
            html = self._get_plain(url)
            if self.render == "auto" and self._render_unavailable is None and self._needs_rendering(html):
                try:
                    rendered = self._get_rendered(url)
                    if rendered and len(rendered) > len(html):
                        return rendered
                except ImportError as exc:  # playwright not installed: say so once, not for every page
                    self._render_unavailable = str(exc)
                    print(f"[warn] JS rendering unavailable ({exc}); continuing without it. "
                          "Install it with: pip install playwright && playwright install chromium")
                except Exception as exc:
                    print(f"[warn] Browser fallback failed for {url}: {exc}")
            return html
        except Exception as exc:  # network error, timeout, browser error
            print(f"[warn] {url}: {exc}")
            return None

    @staticmethod
    def _needs_rendering(html):
        """Heuristic only: detect likely client-rendered pages, not a guarantee.
        Looks at the *visible* text (scripts, styles and <noscript> removed), so the 'enable JavaScript'
        notice or a __NEXT_DATA__ blob inside a fully server-rendered page does not trigger it."""
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html or "", "html.parser")
        for t in soup(["script", "style", "noscript"]):
            t.decompose()
        n = len(" ".join(soup.stripped_strings))
        markers = ("__next_data__", "__nuxt__", "enable javascript", "javascript is required")
        return n < 350 or (n < 1500 and any(m in (html or "").lower() for m in markers))

    def get_raw(self, url):
        """Plain HTTP GET (never rendered) for non-HTML resources such as sitemaps; transparently un-gzips.
        Honours robots.txt and the delay. Returns text or None."""
        if not self.allowed(url):
            return None
        self._wait()
        try:
            r = self.session.get(url, timeout=self.timeout)
            r.raise_for_status()
            data = r.content
            if data[:2] == b"\x1f\x8b":
                data = gzip.decompress(data)
            return data.decode(r.encoding or "utf-8", errors="replace")
        except Exception as exc:
            print(f"[warn] {url}: {exc}")
            return None

    def robots_sitemaps(self, root):
        """Sitemap URLs declared in the site's robots.txt (empty list if none)."""
        try:
            r = self.session.get(root + "/robots.txt", timeout=self.timeout)
            if r.status_code != 200:
                return []
            return [ln.split(":", 1)[1].strip() for ln in r.text.splitlines() if ln.lower().startswith("sitemap:")]
        except Exception:
            return []

    def _get_plain(self, url):
        r = self.session.get(url, timeout=self.timeout)
        r.raise_for_status()
        return r.text

    def _get_rendered(self, url):
        if self._browser is None:
            from playwright.sync_api import sync_playwright  # optional dependency
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch()
        page = self._browser.new_page(user_agent=USER_AGENT)
        try:
            page.goto(url, wait_until="networkidle", timeout=self.timeout * 1000)
            return page.content()
        finally:
            page.close()

    def close(self):
        if self._browser:
            self._browser.close()
            self._pw.stop()
        self.session.close()
