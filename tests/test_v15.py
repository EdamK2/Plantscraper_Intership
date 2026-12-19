"""Tests for v1.5: heading-aware classification, text-cleaning fixes, sitemap fallback, quieter fetcher."""
import gzip
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from plantscraper.extract import extract_blocks, extract_lines, extract_structure, latin_names
from plantscraper.fetch import Fetcher
from plantscraper.scraper import build_record, collect_plant_urls, run
from plantscraper.structure import classify_lines, heading_categories, is_advice, sentences, summary


def test_heading_categories():
    assert heading_categories("Where to grow geums") == ("sun_light", "soil")
    assert heading_categories("How to prune wisteria") == ("pruning",)
    assert heading_categories("Pests and diseases") == ("pests_diseases",)
    assert heading_categories("When to plant geums") == ("planting_sowing",)
    assert heading_categories("How to grow geums") is None


def test_headings_file_sentences_even_without_keywords():
    lines = ["How to grow cosmos", "Where to grow cosmos",
             "Cosmos need a warm spot to flower well through the summer.",
             "How to prune cosmos",
             "Pinch out the tips of young plants to make them bushier."]
    res = classify_lines(lines, [(1, 2), (3, 2)])
    assert any("warm spot" in s for s in res["sun_light"])
    assert any("Pinch out" in s for s in res["pruning"])


def test_sub_headings_inherit_section_and_strong_override():
    lines = ["Pruning", "Climbing honeysuckles", "Those that flower early should be cut back after flowering ends.",
             "Pests", "Aphids can be a real problem for climbing honeysuckles in dry summers."]
    res = classify_lines(lines, [(0, 2), (1, 7), (3, 2)])
    assert any("flower early" in s for s in res["pruning"])
    assert any("Aphids" in s for s in res["pests_diseases"])


def test_empty_topics_are_backfilled_from_keywords():
    lines = ["Overview", "Water regularly during hot weather to keep the compost moist."]
    res = classify_lines(lines, [(0, 2)])
    assert res["watering"]


def test_no_headings_matches_keyword_behaviour():
    sents = ["Water regularly in summer and keep the soil moist."]
    assert build_record("http://x/a", "t", sents, None)["categories"]["watering"]


def test_sentence_splitter_keeps_abbreviations():
    out = sentences(["Use peat-free John Innes No. 3 compost. Water well afterwards in dry spells."])
    assert out == ["Use peat-free John Innes No. 3 compost.", "Water well afterwards in dry spells."]
    assert len(sentences(["Use loam, e.g. John Innes, for pots. Feed them every week in summer."])) == 2


def test_br_splits_glued_paragraphs_and_bold_runin_headings():
    html = ("<main><h1>T</h1><p>First paragraph is quite long here.<br>Second paragraph is also long here.</p>"
            "<p><strong>Climbing honeysuckles</strong> Those that flower early should be pruned.</p></main>")
    blocks = extract_blocks(html)
    assert (0, "First paragraph is quite long here.") in blocks
    assert (0, "Second paragraph is also long here.") in blocks
    assert (7, "Climbing honeysuckles") in blocks
    assert (0, "Those that flower early should be pruned.") in blocks


def test_repeated_phrase_heading_is_split():
    blocks = extract_blocks("<main><p>Shrubby honeysuckles Shrubby honeysuckles grow in sun or partial shade.</p></main>")
    assert blocks[0] == (7, "Shrubby honeysuckles")
    assert blocks[1][1].startswith("Shrubby honeysuckles grow")


def test_calendar_widget_removed():
    months = "".join(f"<li>{m}</li>" for m in "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())
    html = f"<main><h1>Geums</h1><ul>{months}</ul><p>Plant</p><p>yes</p><p>Cut Back</p><p>Geums are popular hardy perennials for borders.</p></main>"
    lines = extract_lines(html)
    assert lines == ["Geums", "Geums are popular hardy perennials for borders."]


def test_extract_structure_flags_headings_but_not_h1():
    lines, heads = extract_structure("<main><h1>Title</h1><h2>Where to grow</h2><p>Some body text goes here.</p></main>")
    assert heads == [(1, 2)] and lines[0] == "Title"


def test_medicinal_video_and_guide_pointers_are_not_advice():
    assert not is_advice("Bacopa monnieri is a creeping herb used for treating Alzheimer's and anxiety.")
    assert not is_advice("In this vintage clip, Joe demonstrates how to prune honeysuckle growing on an obelisk.")
    assert not is_advice("All you need to know about sowing and growing nasturtiums, in our expert Grow Guide.")
    assert is_advice("Prune honeysuckle after flowering to keep a neat shape.")


def test_water_in_other_senses_is_not_watering():
    from plantscraper.structure import classify
    res = classify(["Spray them off with a jet of water or let ladybirds remove them.",
                    "Place each cutting in water to develop roots over two weeks.",
                    "The leaves taste peppery, being related to watercress, in salads."])
    assert res["watering"] == []
    assert classify(["Water regularly during hot weather and dry spells."])["watering"]


def test_summary_skips_teasers():
    lines = ["Nasturtiums", "All you need to know about sowing and growing nasturtiums, in our expert Grow Guide.",
             "Nasturtiums are easy annuals that flower from midsummer until the first frosts arrive."]
    assert summary(lines, "Nasturtiums").startswith("Nasturtiums are easy annuals")


def test_latin_name_prefers_species_over_cultivar_mentions():
    html = ("<main><p>The <em>Tropaeolum majus</em> types trail. <em>Tropaeolum majus</em> is the common one.</p>"
            "<p><em>Tropaeolum minus</em> ‘Phoenix’ and <em>Tropaeolum minus</em> ‘Bloody Mary’ are compact.</p></main>")
    assert latin_names(html)[0] == "Tropaeolum majus"
    assert "Tropaeolum minus" in latin_names(html)


def test_promo_rule_is_not_topic_specific():
    from plantscraper.quality import page_type
    assert page_type("How to care for a Christmas tree", "http://x/how-to-care-for-a-christmas-tree/") == "guide"
    assert page_type("Stowe Gardens 2-for-1 entry", "http://x/stowe/") == "promo"


def test_needs_rendering_ignores_noscript_and_framework_markers():
    body = " ".join(["Real server rendered article text."] * 120)
    full = f"<html><body><noscript>Please enable JavaScript</noscript><script>window.__NEXT_DATA__={{}}</script><main>{body}</main></body></html>"
    assert Fetcher._needs_rendering(full) is False
    assert Fetcher._needs_rendering("<html><body><div id='root'></div><script>__NEXT_DATA__</script></body></html>") is True


def test_missing_playwright_warns_once(monkeypatch, capsys):
    f = Fetcher(delay=0, render="auto", respect_robots=False)
    monkeypatch.setattr(f, "_get_plain", lambda url: "<html><body>tiny</body></html>")
    def boom(url):
        raise ImportError("No module named 'playwright'")
    monkeypatch.setattr(f, "_get_rendered", boom)
    for u in ("http://a/1", "http://a/2", "http://a/3"):
        f.get(u)
    assert capsys.readouterr().out.count("JS rendering unavailable") == 1


# ---- sitemap fallback + "max-plants means kept" -------------------------------------------------

def _guide(name):
    tips = ["Water the plant regularly during dry spells in summer.",
            "Prune the stems back hard after the flowers have faded.",
            "Feed with a general fertiliser every spring for strong growth.",
            "Grow it in full sun or light shade for the best flowers.",
            "Sow seed under cover in March and plant out after the last frost.",
            "Add compost and grit to heavy soil to improve drainage."]
    body = "".join(f"<p>{t}</p>" for t in tips)
    return f"<html><body><main><h1>How to grow {name}</h1>{body}</main></body></html>"


def _serve(pages):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            b = pages.get(self.path)
            if b is None:
                self.send_response(404); self.end_headers(); return
            self.send_response(200); self.end_headers()
            self.wfile.write(b if isinstance(b, bytes) else b.encode())
        def log_message(self, *a): pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


def test_sitemap_fallback_adds_urls_and_max_plants_counts_kept(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    names = ["rose", "lily", "tulip", "iris", "peony", "aster"]
    pages = {"/grow/": '<html><body><main><h1>Listing</h1><a href="/grow/rose/">Rose</a></main></body></html>',
             "/grow/rose/": _guide("rose")}
    for n in names[1:]:
        pages[f"/grow/{n}/"] = _guide(n)
    pages["/grow/best-lawn-mowers-review/"] = "<html><body><main><h1>Mowers</h1></main></body></html>"
    pages["/grow/stowe-2-for-1-entry/"] = "<html><body><main><h1>Entry</h1></main></body></html>"
    sm_children = "".join(f"<url><loc>__B__/grow/{n}/</loc></url>" for n in names) + \
        "<url><loc>__B__/grow/best-lawn-mowers-review/</loc></url><url><loc>__B__/grow/stowe-2-for-1-entry/</loc></url>" \
        "<url><loc>__B__/other/zzz/</loc></url>"
    srv, base = _serve(pages)
    try:
        pages["/robots.txt"] = f"User-agent: *\nSitemap: {base}/sitemap_index.xml\n"
        pages["/sitemap_index.xml"] = f"<sitemapindex><sitemap><loc>{base}/s1.xml.gz</loc></sitemap></sitemapindex>"
        pages["/s1.xml.gz"] = gzip.compress(f"<urlset>{sm_children.replace('__B__', base)}</urlset>".encode())
        f = Fetcher(delay=0)
        urls = collect_plant_urls(f, base + "/grow/", max_plants=3, sitemap="auto", candidate_factor=3)
        assert base + "/grow/lily/" in urls and base + "/other/zzz/" not in urls          # section-limited
        assert not any("review" in u or "2-for-1" in u for u in urls)                    # slug pre-filter
        assert collect_plant_urls(f, base + "/grow/", max_plants=3, sitemap="off") == [base + "/grow/rose/"]
        recs = run(Fetcher(delay=0), base + "/grow/", max_plants=3, progress=lambda *_: None, min_care=3, min_topics=2)
        assert len(recs) == 3                                                             # stops at 3 kept
    finally:
        srv.shutdown()
