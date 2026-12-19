"""HTML -> clean text, care sentences, plant links, pagination."""
import re
from collections import Counter
from urllib.parse import parse_qsl, urldefrag, urlencode, urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup, NavigableString

NOISE_TAGS = ["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "iframe"]
TRASH_WORDS = {"plants", "home", "save", "sponsored content", "grow plants", "all plants",
               "ad", "buy now", "add to cart", "how to", "menu", "search", "subscribe", "sign in"}
TRASH_SUBSTR = ["$", "£", "€", "facebook", "instagram", "pinterest", "twitter", "share",
                "sponsor", "cookie", "newsletter", "affiliate", "copyright"]
BAD_URL = re.compile(r"/(login|signin|register|cart|checkout|basket|search|tag|tags|category|"
                     r"author|about|contact|privacy|terms|cookie|newsletter|shop|account)(/|$)", re.I)


def _soup(html):
    return BeautifulSoup(html, "html.parser")


def page_title(html):
    s = _soup(html)
    h1 = s.find("h1")
    if h1 and h1.get_text(strip=True):
        return _clean(h1.get_text(" ", strip=True))
    return _clean(s.title.get_text(" ", strip=True)) if s.title else ""


BLOCK = ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "td", "th", "dd", "dt"]
TRASH_PREFIX = ("buy ", "published:", "email to", "get practical", "bbc gardeners", "take a look at our",
                "advertisement", "read more", "see also", "loading", "get 6 months", "subscribe",
                "sign up", "great gardening savings", "image:", "photo:")


def _clean(text):
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\s+([,.;:!?)])", r"\1", text).replace("( ", "(")


_HEAD_TAGS = {f"h{i}" for i in range(1, 7)}
_BR = "\u00b6"  # stands in for <br> while text is flattened
_MONTHS = {"jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
           "january", "february", "march", "april", "june", "july", "august", "september", "october",
           "november", "december"}
# "<Genus species> <Genus species> ..." where a heading was glued in front of its own paragraph
_REPEAT = re.compile(rf"^(?P<h>[A-Z][^.!?{_BR}]{{2,60}}?)\s+(?=(?P=h)\b)")


def _lead_bold(e):
    """Text of a <strong>/<b> that opens the element (a run-in heading), else None."""
    for c in e.children:
        if isinstance(c, NavigableString):
            if str(c).strip():
                return None
            continue
        return _clean(c.get_text(" ", strip=True)) if c.name in ("strong", "b") else None
    return None


def _element_parts(e):
    """[(level, text)] for one block element. level 0 = body text, 1-6 = <hN>, 7 = bold run-in heading.
    <br> splits an element into separate lines, so glued paragraphs come apart."""
    for br in e.find_all("br"):
        br.replace_with(f" {_BR} ")
    full = _clean(e.get_text(" ", strip=True))
    if e.name in _HEAD_TAGS:
        return [(int(e.name[1]), _clean(full.replace(_BR, " ")))]
    out, rest = [], full
    lead = _lead_bold(e)
    if lead and 2 <= len(lead) <= 70 and full.startswith(lead) and not lead.rstrip(":").endswith((".", "!", "?", ",")):
        tail = full[len(lead):].lstrip(f" :\u2013-{_BR}")
        if len(tail) > 15 or not tail:
            out.append((7, lead.rstrip(":").strip()))
            rest = tail
    for chunk in rest.split(_BR):
        chunk = _clean(chunk)
        m = _REPEAT.match(chunk)
        if m:
            out.append((7, m.group("h")))
            chunk = chunk[m.end():]
        if chunk:
            out.append((0, chunk))
    return out


def _strip_calendar(blocks):
    """Drop 'Jan Feb ... Dec' month-calendar widgets and the short legend that follows them."""
    out, i, n = [], 0, len(blocks)
    while i < n:
        j = i
        while j < n and blocks[j][0] == 0 and blocks[j][1].lower().rstrip(".") in _MONTHS:
            j += 1
        if j - i >= 6:
            while j < n and blocks[j][0] == 0 and len(blocks[j][1].split()) <= 2:
                j += 1
            i = j
            continue
        out.append(blocks[i])
        i += 1
    return out


def extract_blocks(html):
    """Useful text as [(level, text)], in page order. Prefers <main>, then <article>, <section>, <body>."""
    s = _soup(html)
    for t in s(NOISE_TAGS):
        t.decompose()
    blocks = s.find_all("main") or s.find_all("article") or s.find_all("section") \
        or ([s.body] if s.body else [])
    out, seen = [], set()
    for b in blocks:
        els = [e for e in b.find_all(BLOCK) if not e.find(BLOCK)] or [b]  # innermost blocks only
        for e in els:
            for level, text in _element_parts(e):
                line = re.sub(r"\s*Image: [^.]*$", "", text)
                low = line.lower()
                if len(line) < 3 or low in TRASH_WORDS or low.startswith(TRASH_PREFIX) \
                        or any(x in low for x in TRASH_SUBSTR):
                    continue
                if level == 0:
                    if line in seen:
                        continue
                    seen.add(line)
                elif out and out[-1] == (level, line):
                    continue
                out.append((level, line))
    return _strip_calendar(out)


def extract_structure(html):
    """(lines, headings): headings is [(line_index, level)] for h2-h6 and bold run-in headings
    (the page's own h1 is just a normal line)."""
    blocks = extract_blocks(html)
    return [t for _, t in blocks], [(i, lv) for i, (lv, _) in enumerate(blocks) if lv >= 2]


def extract_lines(html):
    """Useful text, one entry per paragraph/heading/list item (inline links stay in their sentence)."""
    return [t for _, t in extract_blocks(html)]


def _norm(url):
    url, _ = urldefrag(url)
    p = urlparse(url)
    q = urlencode(sorted((k, v) for k, v in parse_qsl(p.query) if k.lower() != "page"))
    return urlunparse((p.scheme, p.netloc.lower(), p.path.rstrip("/") or "/", "", q, ""))


def plant_links(html, listing_url, same_section=True):
    """Links to plant pages on a listing page: same site, inside <main>, not nav/footer,
    not the listing itself, and not obviously a utility page."""
    s = _soup(html)
    for t in s(NOISE_TAGS):
        t.decompose()
    container = s.find("main") or s.body or s
    base = urlparse(listing_url)
    listing = _norm(listing_url)
    section = base.path.rstrip("/") + "/"
    found, seen = [], set()
    for a in container.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        u = urljoin(listing_url, href)
        p = urlparse(u)
        if p.scheme not in ("http", "https") or p.netloc.lower() != base.netloc.lower():
            continue
        n = _norm(u)
        if same_section and not (p.path.rstrip("/") + "/").startswith(section):
            continue  # e.g. /wildlife/, /premium/, /product-guides/ when listing is /how-to/grow-plants/
        if n == listing or n in seen or BAD_URL.search(p.path) or p.path in ("", "/"):
            continue
        if a.get("rel") and "next" in a["rel"]:
            continue
        if re.fullmatch(r"(next|previous|prev|more|[›»‹«\d]+)", a.get_text(strip=True), re.I):
            continue
        seen.add(n)
        found.append(urldefrag(u)[0])
    return found


def next_page(html, current_url):
    """URL of the next listing page (rel=next or a 'Next' link), else None."""
    s = _soup(html)
    a = s.find("a", rel=lambda r: r and "next" in r, href=True) or \
        next((x for x in s.find_all("a", href=True)
              if re.fullmatch(r"(next|next page|›|»)", x.get_text(strip=True), re.I)), None)
    return urljoin(current_url, a["href"]) if a else None


_BINOMIAL = re.compile(r"^(?:[A-Z][a-z]{2,}\s+(?:\u00d7\s?)?[a-z]{3,}|[A-Z][a-z]{2,}\s+\u00d7\s?[A-Z]?[a-z]{3,})"
                       r"(?:\s+(?:subsp\.|var\.|f\.)\s+[a-z]{3,})?(?:\s+['\u2018][^'\u2019]+['\u2019])?$")
_LABELLED = re.compile(r"(?:botanical|latin|scientific)\s+name\s*:?\s*([A-Z][a-z]{2,}\s+(?:\u00d7\s?)?[a-z]{3,})", re.I)
_PAREN = re.compile(r"\(([A-Z][a-z]{3,}\s+[a-z]{3,})\)")
_NOT_GENUS = {"Image", "Photo", "Credit", "Read", "Some", "These", "This", "They", "Water", "Plant", "Plants", "Garden",
              "Check", "Take", "Pick", "Buy", "Make", "Keep", "Once", "When", "While", "Sow", "Prune"}


_CULTIVAR_AFTER = re.compile(r"^\s*['\u2018\u2019\"]")
_PLAIN_CULTIVAR = re.compile(r"\b([A-Z][a-z]{3,}\s+(?:\u00d7\s?)?[a-z]{3,})\s+['\u2018]")


def latin_names(html, lines=(), title=""):
    """Latin binomials found in italic tags, 'Botanical name:' labels or '(Genus species)' parentheses,
    best first. Scoring prefers species named on their own over cultivar mentions ("Genus species 'Name'"),
    labelled names, and names in the intro. Suggestions only; not botanically verified."""
    s = _soup(html) if html else None
    found = Counter()
    if s is not None:
        for t in s.find_all(["em", "i"]):
            txt = _clean(t.get_text(" ", strip=True))
            if _BINOMIAL.match(txt) and txt.split()[0] not in _NOT_GENUS:
                nxt = t.next_sibling
                cultivar = "\u2018" in txt or "'" in txt or (isinstance(nxt, NavigableString) and _CULTIVAR_AFTER.match(str(nxt)))
                found[re.sub(r"\s+['\u2018].*$", "", txt)] += 0.5 if cultivar else 1
        text = s.get_text(" ", strip=True)
    else:
        text = " ".join(lines)
    for m in _LABELLED.finditer(text):
        found[_clean(m.group(1))] += 3
    for m in _PAREN.finditer(" ".join(lines) or text):
        if m.group(1).split()[0] not in _NOT_GENUS:
            found[m.group(1)] += 1
    # plain-text cultivar lists ("Genus species 'Name'") count lightly, and only for a genus already confirmed above
    genera = {n.split()[0] for n in found}
    for m in _PLAIN_CULTIVAR.finditer(" ".join(lines) or text):
        if m.group(1).split()[0] in genera:
            found[m.group(1)] += 0.5
    intro = " ".join(list(lines)[:12]) if lines else ""
    for n in list(found):
        if n in intro or n in title:
            found[n] += 2
    return [n for n, _ in found.most_common(3)]
