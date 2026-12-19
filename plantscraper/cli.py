"""Command line interface: python -m plantscraper <url> [options]"""
import argparse
import sys
from pathlib import Path

from .fetch import Fetcher
from .quality import PAGE_TYPES
from .scraper import run, validate_url
from .storage import save, save_knowledge
from .knowledge import crawl_knowledge, extract_page


def main(argv=None):
    ap = argparse.ArgumentParser(prog="plantscraper", description="Scrape plant-care text from gardening sites.")
    ap.add_argument("url", nargs="?", help="plant page (single) or plant listing page (collection)")
    ap.add_argument("-m", "--mode", choices=["single", "collection", "site"], default="collection")
    ap.add_argument("--max-pages", type=int, help="plant/collection mode: max listing pages to walk (default 10); "
                    "knowledge site mode: max pages to crawl (default 100)")
    ap.add_argument("--max-plants", type=int, help="stop after N plant pages have been kept (pages that fail the filters do not count)")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between requests")
    ap.add_argument("-o", "--out", default="output")
    ap.add_argument("-f", "--formats", default="csv,json,txt")
    ap.add_argument("--title-contains", action="append", metavar="TEXT",
                    help="keep only pages whose title contains TEXT (repeatable), e.g. \"how to grow\"")
    ap.add_argument("--min-care", type=int, default=8, metavar="N",
                    help="skip pages with fewer than N care sentences (default 8; 0 keeps everything)")
    ap.add_argument("--min-topics", type=int, default=3, metavar="N", help="skip pages covering fewer than N care topics")
    ap.add_argument("--page-types", default="guide,problem", metavar="LIST",
                    help="plant dataset: page types to keep, comma separated. Choices: guide, problem, listicle, review, "
                         "media, promo, seasonal, other, or 'all' (default: guide,problem)")
    ap.add_argument("--any-section", action="store_true",
                    help="follow plant links outside the listing's URL path")
    ap.add_argument("--render", choices=["off", "on", "auto"], default="auto", help="JS rendering: auto fallback (default), always on, or off")
    ap.add_argument("--no-all-pages", action="store_true",
                    help="plant dataset: do not write the unfiltered 'all_pages/' dataset next to the clean one")
    ap.add_argument("--sitemap", choices=["auto", "on", "off"], default="auto",
                    help="add candidate pages from the site's sitemap: auto = only when the listing yields too few "
                         "(default), on = always, off = never")
    ap.add_argument("--max-sitemaps", type=int, default=25, metavar="N", help="max sitemap files to download (default 25)")
    ap.add_argument("--ignore-robots", action="store_true")
    ap.add_argument("--dataset", choices=["plant", "knowledge"], default="plant",
                    help="knowledge = broad gardening facts; plant = legacy plant-care format")
    ap.add_argument("--classifier", choices=["rules", "zero-shot"], default="rules",
                    help="topic classifier for knowledge mode; zero-shot requires the semantic extra")
    ap.add_argument("--classifier-model", default="valhalla/distilbart-mnli-12-1",
                    help="Hugging Face zero-shot model (used with --classifier zero-shot)")
    ap.add_argument("--confidence-threshold", type=float, default=0.35,
                    help="minimum zero-shot topic score, between 0 and 1")
    ap.add_argument("--max-topics", type=int, default=3,
                    help="maximum semantic topic labels per fact")
    a = ap.parse_args(argv)

    if not a.url:
        ap.error("a start URL is required")
    url = a.url
    page_types = PAGE_TYPES if a.page_types.strip().lower() == "all" else tuple(
        t.strip().lower() for t in a.page_types.split(",") if t.strip())
    bad = [t for t in page_types if t not in PAGE_TYPES]
    if bad:
        ap.error(f"unknown --page-types value(s): {', '.join(bad)}")
    if not validate_url(url):
        sys.exit("URL must be a valid http(s) address.")
    f = Fetcher(delay=a.delay, render={"off": False, "on": True, "auto": "auto"}[a.render], respect_robots=not a.ignore_robots)
    everything = [] if (a.dataset == "plant" and not a.no_all_pages) else None
    try:
        if a.dataset == "knowledge":
            if a.mode == "single":
                html = f.get(url)
                records = [extract_page(html, url, a.classifier, a.classifier_model,
                                        a.confidence_threshold, a.max_topics)] if html else []
            else:
                records = crawl_knowledge(f, url, max_pages=a.max_plants or a.max_pages or 100,
                                          classifier=a.classifier, classifier_model=a.classifier_model,
                                          confidence_threshold=a.confidence_threshold, max_topics=a.max_topics)
        else:
            if a.mode == "site":
                sys.exit("--mode site is available with --dataset knowledge; use --dataset plant for listing/single mode.")
            records = run(f, url, a.mode, a.max_pages or 10, a.max_plants, title_contains=a.title_contains,
                          min_care=a.min_care, min_topics=a.min_topics, same_section=not a.any_section, page_types=page_types,
                          sitemap=a.sitemap, max_sitemaps=a.max_sitemaps, all_records=everything)
    finally:
        f.close()
    if not records and not everything:
        sys.exit("Nothing scraped (blocked, unreachable or empty).")
    if not records:
        print("[warn] every page was filtered out; see all_pages/ (or relax --page-types / --min-care).")
    paths = save_knowledge(records, a.out) if a.dataset == "knowledge" else save(records, a.out, tuple(a.formats.split(",")))
    if everything:  # unfiltered companion dataset, same formats, in its own folder
        paths += save(everything, str(Path(a.out) / "all_pages"), tuple(a.formats.split(",")), stem="plant_data_all")
    for p in paths:
        print("saved", p)
    return 0
