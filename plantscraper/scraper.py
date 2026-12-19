"""Core scraping workflow."""
import html as _html
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

from .extract import BAD_URL, _norm, extract_structure, latin_names, next_page, page_title, plant_links
from .quality import DEFAULT_TYPES, _slug, is_guide, page_type, plant_signal
from .structure import classify, classify_lines, plant_name, sentences, summary

CANDIDATE_FACTOR = 3   # fetch up to N x max_plants candidate pages, because filters drop many of them
FETCH_CAP_FACTOR = 6   # ...but never more than this many pages in total (politeness / runtime guard)


def validate_url(url):
    """Must be an http(s) URL with a host."""
    p = urlparse(url)
    return p.scheme in ("http", "https") and bool(p.netloc)


def build_record(url, title, lines, html=None, scraped_at=None, headings=None):
    """Turn already-extracted lines into a structured record (also used to re-process old exports).
    `headings` = [(line_index, level)]; when given, section headings drive the topic classification."""
    heads = {i for i, _ in headings} if headings else set()
    sents = sentences([ln for i, ln in enumerate(lines) if i not in heads])
    cats = classify_lines(lines, headings) if headings else classify(sents)
    ptype = page_type(title, url)
    latin = latin_names(html, lines, title)
    return {"url": url, "title": title, "name": plant_name(title), "latin_name": latin[0] if latin else "",
            "latin_alternatives": latin[1:],
            "page_type": ptype, "plant_signal": plant_signal(lines), "summary": summary(lines, title),
            "categories": cats,
            "care_sentences": [x for x in dict.fromkeys(sents) if any(x in v for v in cats.values())],
            "lines": lines, "headings": [list(h) for h in (headings or [])],
            "scraped_at": scraped_at or datetime.now(timezone.utc).isoformat(timespec="seconds")}


def scrape_plant(fetcher, url):
    html = fetcher.get(url)
    if html is None:
        return None
    lines, headings = extract_structure(html)
    return build_record(url, page_title(html), lines, html, headings=headings)


_LOC = re.compile(r"<loc>\s*(?:<!\[CDATA\[)?\s*(.*?)\s*(?:\]\]>)?\s*</loc>", re.I | re.S)
_NOT_PAGE = re.compile(r"\.(?:jpe?g|png|gif|webp|svg|mp4|pdf)(?:\?|$)", re.I)


def sitemap_urls(fetcher, site_url, section="/", max_sitemaps=25):
    """Page URLs from the site's sitemap(s), limited to the host and URL section of `site_url`.
    Uses the Sitemap: lines in robots.txt (else /sitemap.xml); follows sitemap indexes, likely-relevant
    child sitemaps first, up to `max_sitemaps` files."""
    p = urlparse(site_url)
    root = f"{p.scheme}://{p.netloc}"
    queue = fetcher.robots_sitemaps(root) or [root + "/sitemap.xml"]
    seen_maps, locs, fetched = set(), [], 0
    while queue and fetched < max_sitemaps:
        sm = queue.pop(0)
        if sm in seen_maps:
            continue
        seen_maps.add(sm)
        xml = fetcher.get_raw(sm)
        fetched += 1
        if not xml:
            continue
        found = [_html.unescape(x) for x in _LOC.findall(xml)]
        if "<sitemapindex" in xml.lower():
            found.sort(key=lambda u: not re.search(r"how-?to|grow|plant|guide|article|post|page|content", u, re.I))
            queue = found + queue
        else:
            locs += found
    out, seen = [], set()
    for u in locs:
        q = urlparse(u)
        if q.netloc.lower() != p.netloc.lower() or _NOT_PAGE.search(u) or BAD_URL.search(q.path):
            continue
        if not (q.path.rstrip("/") + "/").startswith(section):
            continue
        n = _norm(u)
        if n not in seen:
            seen.add(n)
            out.append(u)
    return out


def _rank_sitemap_urls(urls, page_types):
    """Cheap pre-filter from the URL slug alone: drop slugs that are clearly reviews, promos, listicles, media
    or seasonal pages; put likely growing guides first. Final decisions still use the page itself."""
    ranked = []
    for u in urls:
        slug = _slug(u)
        t = page_type(slug, u)
        if t in page_types:
            ranked.append((0 if re.search(r"\b(?:grow|growing|care|plant|prune|sow)\b", slug) else 1, u))
        elif t == "other":
            ranked.append((2, u))
    return [u for _, u in sorted(ranked, key=lambda x: x[0])]


def collect_plant_urls(fetcher, listing_url, max_pages=10, max_plants=None, same_section=True,
                       sitemap="off", max_sitemaps=25, page_types=DEFAULT_TYPES, candidate_factor=1):
    """Walk the listing pages (rel=next / 'Next' link, fallback ?page=N); stop when no new links.
    sitemap: 'off', 'on' (always add sitemap URLs) or 'auto' (only when the listing walk found fewer
    candidates than needed, e.g. because it uses JavaScript 'load more')."""
    want = max_plants * candidate_factor if max_plants else None
    urls, seen_pages, page_url, n = [], set(), listing_url, 1
    while page_url and page_url not in seen_pages and n <= max_pages:
        seen_pages.add(page_url)
        html = fetcher.get(page_url)
        if html is None:
            break
        new = [u for u in plant_links(html, listing_url, same_section) if u not in urls]
        if not new and n > 1:
            print("No more pages")
            break
        urls += new
        if want and len(urls) >= want:
            return urls[:want] if candidate_factor == 1 else urls
        n += 1
        nxt = next_page(html, page_url)
        if not nxt:
            sep = "&" if "?" in listing_url else "?"
            nxt = f"{listing_url}{sep}page={n}"
        page_url = nxt
    if sitemap == "on" or (sitemap == "auto" and want and len(urls) < want):
        section = urlparse(listing_url).path.rstrip("/") + "/" if same_section else "/"
        have = {_norm(u) for u in urls} | {_norm(listing_url)}
        extra = [u for u in _rank_sitemap_urls(sitemap_urls(fetcher, listing_url, section, max_sitemaps), page_types)
                 if _norm(u) not in have]
        print(f"Sitemap: {len(extra)} more candidate URLs")
        urls += extra
        cap = max_plants * FETCH_CAP_FACTOR if max_plants else None
        if cap:
            urls = urls[:cap]
    return urls


def run(fetcher, url, mode="collection", max_pages=10, max_plants=None, progress=print, title_contains=None,
        min_care=8, min_topics=3, same_section=True, page_types=DEFAULT_TYPES, sitemap="auto", max_sitemaps=25, all_records=None):
    """Scrape and filter. max_plants = number of pages *kept*: candidates are fetched until that many pass
    the filters (bounded by FETCH_CAP_FACTOR x max_plants fetches).
    all_records: optional list that receives a copy of every fetched page with `kept` and `skip_reason`."""
    if mode == "single":
        targets = [url]
    else:
        targets = collect_plant_urls(fetcher, url, max_pages, max_plants, same_section, sitemap, max_sitemaps,
                                     page_types, candidate_factor=CANDIDATE_FACTOR)
    records = []
    for i, u in enumerate(targets, 1):
        if max_plants and len(records) >= max_plants:
            break
        progress(f"[{i}/{len(targets)}] {u}")
        r = scrape_plant(fetcher, u)
        if r is None:
            continue
        why = ""
        if title_contains and not any(t.lower() in r["title"].lower() for t in title_contains):
            why = "title filter"
        elif min_care:
            ok, why = is_guide(r, min_care, min_topics, page_types)
            why = "" if ok else why
        if all_records is not None:  # unfiltered copy for the 'all pages' dataset
            all_records.append({**r, "kept": not why, "skip_reason": why})
        if why:
            progress(f"   skipped ({why})")
        else:
            records.append(r)
    return records
