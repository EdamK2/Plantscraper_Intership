import csv
import json

from plantscraper.cli import main
from plantscraper.extract import extract_lines, plant_links
from plantscraper.fetch import Fetcher
from plantscraper.scraper import collect_plant_urls, run, scrape_plant, validate_url
from tests.conftest import PAGES


def test_validate_url():
    assert validate_url("https://www.gardenersworld.com/plants/")
    assert validate_url("https://example.com/news")  # no longer requires 'plant'/'garden'
    assert not validate_url("example.com/news")
    assert not validate_url("ftp://garden.com")


def test_extract_lines_cleans_noise():
    lines = extract_lines(PAGES["/plants/rose"])
    assert "Rose" in lines
    assert all("£" not in l and "Buy now" not in l and "Facebook" not in l for l in lines)
    assert lines.count("Height: 2m") == 1  # de-duplicated
    assert "Login" not in lines and "Home" not in lines  # nav removed


def test_care_sentences():
    s = __import__("plantscraper.structure",fromlist=["x"]).sentences(extract_lines(PAGES["/plants/rose"]))
    assert any("Water regularly" in x for x in s)
    assert not any("Height" in x for x in s)


def test_plant_links_excludes_nav_footer_and_listing(site):
    links = plant_links(PAGES["/plants"], site + "/plants")
    assert links == [site + "/plants/rose", site + "/plants/gorse"]


def test_collection_pagination_dedupes(site):
    f = Fetcher(delay=0)
    urls = collect_plant_urls(f, site + "/plants")
    assert urls == [site + f"/plants/{n}" for n in ("rose", "gorse", "lavender")]
    assert len(collect_plant_urls(f, site + "/plants", max_plants=2)) == 2


def test_robots_respected(site):
    f = Fetcher(delay=0)
    assert scrape_plant(f, site + "/private") is None
    assert scrape_plant(Fetcher(delay=0, respect_robots=False), site + "/private")["title"] == "Secret"


def test_404_returns_none(site):
    assert scrape_plant(Fetcher(delay=0), site + "/nope") is None


def test_run_single(site):
    r = run(Fetcher(delay=0), site + "/plants/gorse", mode="single", progress=lambda *_: None, min_care=0)
    assert r[0]["title"] == "Gorse" and r[0]["care_sentences"]


def test_cli_end_to_end(site, tmp_path):
    main([site + "/plants", "--delay", "0", "--min-care", "0", "-o", str(tmp_path)])
    rows = list(csv.DictReader((tmp_path / "plant_data.csv").open(encoding="utf-8")))
    assert [r["title"] for r in rows] == ["Rose", "Gorse", "Lavender"]
    data = json.loads((tmp_path / "plant_data.json").read_text(encoding="utf-8"))
    assert len(data) == 3
    assert len(list((tmp_path / "plant_data_txt").glob("*.txt"))) == 3


def test_render_mode(site):
    import pytest
    pytest.importorskip("playwright")
    f = Fetcher(delay=0, render=True)
    try:
        r = scrape_plant(f, site + "/plants/rose")
    except Exception as e:
        pytest.skip(str(e))
    finally:
        f.close()
    if r is None:
        pytest.skip("Playwright Chromium browser is not installed or page could not be rendered")
    assert r["title"] == "Rose"


def test_inline_links_stay_in_sentence_and_boilerplate_removed():
    html = ("<main><h1>Pots</h1><p>Ad</p><p>Published: Monday</p><p>Email to a friend</p>"
            "<p>Try it with <a href='/x'>creeping Jenny</a> ( <em>Lysimachia</em> ), tulips or primroses.</p>"
            "<p>Buy 'Gold' from Suttons</p><ul><li><p>Water well in summer.</p></li></ul></main>")
    lines = extract_lines(html)
    assert lines == ["Pots", "Try it with creeping Jenny (Lysimachia), tulips or primroses.",
                     "Water well in summer."]


def test_same_section_only_and_title_spacing():
    from plantscraper.extract import page_title
    html = ("<main><a href='/how-to/grow-plants/a'>a</a><a href='/premium/b'>b</a>"
            "<a href='/wildlife/c'>c</a></main>")
    base = "https://x.com/how-to/grow-plants/"
    assert plant_links(html, base) == ["https://x.com/how-to/grow-plants/a"]
    assert len(plant_links(html, base, same_section=False)) == 3
    assert page_title("<h1>How to grow and care for<a>Osmanthus</a></h1>") == "How to grow and care for Osmanthus"
    assert extract_lines("<main><p>Nice tree.</p><p>Hello there. Image: Jason Ingram</p></main>") == \
        ["Nice tree.", "Hello there."]


# ---- data-quality regression tests ----
def _rec(title, cats, url="https://x.com/how-to/p"):
    care = [s for v in cats.values() for s in v]
    return {"title": title, "url": url, "categories": cats, "care_sentences": care}


def test_classify_is_not_over_eager():
    from plantscraper.structure import classify
    c = classify(["Wisteria also offers attractive pea-like seed pods in autumn."])
    assert not any(c.values())  # 'seed' alone is not sowing advice
    c = classify(["Wisterias produce beautiful scented flowers that bloom in May."])
    assert not c["harvest_use"]  # 'bloom' alone is not harvest
    c = classify(["Prune wisteria twice a year, in August and February."])
    assert c["pruning"] and sum(bool(v) for v in c.values()) == 1
    c = classify(["There is no additional care required for wisterias in winter."])
    assert c["temperature_frost"]


def test_classify_limits_categories_per_sentence():
    from plantscraper.structure import MAX_CATEGORIES, classify
    s = "Water well, feed monthly, prune lightly and protect from frost in a sunny soil bed."
    c = classify([s])
    assert sum(s in v for v in c.values()) <= MAX_CATEGORIES


def test_is_guide_rejects_promos_and_thin_pages():
    from plantscraper.quality import is_guide
    full = {k: ["s"] for k in ("watering", "soil", "pruning", "feeding")}
    assert is_guide(_rec("How to grow cosmos", full) | {"care_sentences": ["x"] * 20})[0]
    for t in ("Stowe Gardens 2-for-1 Entry", "5 Christmas tree mistakes", "December",
              "We Polled Hundreds of Gardeners", "Ride Pinterest's huge trend"):
        assert not is_guide(_rec(t, full) | {"care_sentences": ["x"] * 20})[0], t
    assert not is_guide(_rec("How to grow cosmos", {"watering": ["s"]}) | {"care_sentences": ["x"] * 20})[0]  # 1 topic
    assert not is_guide(_rec("How to grow cosmos", full) | {"care_sentences": ["x"] * 3})[0]  # too few


def test_min_care_zero_keeps_everything(site):
    assert len(run(Fetcher(delay=0), site + "/plants", progress=lambda *_: None, min_care=0)) == 3


def test_default_filter_drops_thin_pages(site):
    # mock pages have only ~1 care sentence -> filtered out by default
    assert run(Fetcher(delay=0), site + "/plants", progress=lambda *_: None) == []


def test_long_urls_do_not_collide():
    from plantscraper.storage import slug
    a = "https://x.com/" + "a" * 100 + "/one"
    b = "https://x.com/" + "a" * 100 + "/two"
    assert slug(a) != slug(b)


# ---- v1.4: page types, relevance gate, names, teasers ----
def test_page_type_rules():
    from plantscraper.quality import page_type
    cases = [
        ("How to grow cosmos", "https://x.com/plants/cosmos", "guide"),
        ("How to grow the best tomatoes", "https://x.com/a", "guide"),
        ("The best charcoal BBQs in 2026", "https://x.com/reviews/bbq", "review"),
        ("The best robot mowers, as tested by our experts", "https://x.com/a", "review"),
        ("25 of the best house plants to grow", "https://x.com/a", "listicle"),
        ("Six crops to harvest in August", "https://x.com/a", "listicle"),
        ("Summer conversations", "https://x.com/podcast/summer", "media"),
        ("Monty's gardening jobs for August", "https://x.com/a", "seasonal"),
        ("How to get rid of aphids", "https://x.com/a", "problem"),
        ("Stowe Gardens 2-for-1 Entry", "https://x.com/a", "promo"),
        ("Allotments", "https://x.com/a", "other"),
    ]
    for title, url, expected in cases:
        assert page_type(title, url) == expected, title


def test_is_guide_page_type_and_plant_signal():
    from plantscraper.quality import is_guide
    full = {k: ["s"] for k in ("watering", "soil", "pruning", "feeding")}
    rec = _rec("The best solar lights in 2026", full, "https://x.com/reviews/lights") | {"care_sentences": ["x"] * 30}
    assert not is_guide(rec)[0]
    assert is_guide(rec, allowed_types=("review",))[0]
    guide = _rec("How to grow cosmos", full) | {"care_sentences": ["x"] * 20}
    assert is_guide(guide | {"plant_signal": 40})[0]
    assert not is_guide(guide | {"plant_signal": 1})[0]
    problem = _rec("How to get rid of aphids", {"pests_diseases": ["s"], "watering": ["s"]}) | {"care_sentences": ["x"] * 20}
    assert is_guide(problem)[0]  # problem pages only need 2 topics


def test_plant_name_patterns():
    from plantscraper.structure import plant_name
    assert plant_name("How to grow tomatoes from seed") == "Tomatoes"
    assert plant_name("How to grow and care for Osmanthus") == "Osmanthus"
    assert plant_name("Wisteria: how to grow and care") == "Wisteria"
    assert plant_name("How to care for a peace lily (Spathiphyllum)") == "Peace lily"
    assert plant_name("Sweet peas") == "Sweet peas"


def test_latin_names_from_italics_labels_and_parentheses():
    from plantscraper.extract import latin_names
    html = "<main><h1>Rose</h1><p>The <em>Rosa gallica</em> group is hardy. <i>Rosa gallica</i> again. Take care.</p></main>"
    assert latin_names(html)[0] == "Rosa gallica"
    assert latin_names("<p>Botanical name: Lavandula angustifolia</p>")[0] == "Lavandula angustifolia"
    assert latin_names("", ["Try the peace lily (Spathiphyllum wallisii) indoors."]) == ["Spathiphyllum wallisii"]
    assert latin_names("<p>Pick any that come off easily.</p>") == []


def test_teasers_and_questions_are_not_advice():
    from plantscraper.structure import classify
    c = classify(["Take a look at some of our favourite crops to harvest in August.",
                  "Hungry for a harvest in August?",
                  "Find out how to harvest cucumbers, in Monty Don's video guide.",
                  "Harvest cucumbers when they are about 20cm long."])
    assert c["harvest_use"] == ["Harvest cucumbers when they are about 20cm long."]


def test_fruit_rot_is_not_a_disease_but_root_rot_is():
    from plantscraper.structure import classify
    c = classify(["Pick any ripe fruits promptly or they will soften, split and rot."])
    assert not c["pests_diseases"]
    c = classify(["Overwatering causes root rot in most house plants."])
    assert c["pests_diseases"]


# ---- different page layouts (generic extraction, no per-site selectors) ----
LAYOUT_ARTICLE = ("<html><body><div class='ad'>Ad</div><article><h1>How to grow basil</h1>"
                  "<p>Basil (<em>Ocimum basilicum</em>) loves a sunny, sheltered spot in well-drained soil.</p>"
                  "<p>Water in the morning and avoid wetting the leaves in the evening.</p>"
                  "<p>Pinch out the growing tips regularly to encourage bushy plants and prune flowers off.</p>"
                  "<p>Feed every two weeks with a liquid fertiliser when plants are growing strongly.</p>"
                  "<p>Sow seeds indoors in spring and plant out once frost has passed.</p>"
                  "<p>Basil plants are tender, so protect them from cold nights and frost.</p>"
                  "<p>Harvest the leaves regularly, picking from the top of each plant.</p>"
                  "<p>Watch for slugs and aphids on young leaves and stems of the plant.</p>"
                  "<p>Propagate new plants from softwood cuttings taken in early summer.</p></article></body></html>")
LAYOUT_SECTIONS = LAYOUT_ARTICLE.replace("<article>", "<div><section>").replace("</article>", "</section></div>")
LAYOUT_BODY_ONLY = LAYOUT_ARTICLE.replace("<article>", "<div>").replace("</article>", "</div>")


def test_generic_layouts_give_same_record():
    from plantscraper.scraper import build_record
    from plantscraper.extract import extract_lines, page_title
    results = []
    for html in (LAYOUT_ARTICLE, LAYOUT_SECTIONS, LAYOUT_BODY_ONLY):
        r = build_record("https://x.com/how-to/basil", page_title(html), extract_lines(html), html)
        results.append(r)
        assert r["page_type"] == "guide" and r["name"] == "Basil" and r["latin_name"] == "Ocimum basilicum"
        assert sum(1 for v in r["categories"].values() if v) >= 5
    assert results[0]["care_sentences"] == results[1]["care_sentences"] == results[2]["care_sentences"]


def test_run_filters_by_page_type(tmp_path):
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    review = LAYOUT_ARTICLE.replace("How to grow basil", "The best basil pots, as tested by our experts")
    pages = {"/how-to/": "<main><a href='/how-to/basil'>b</a><a href='/how-to/best'>c</a></main>",
             "/how-to/basil": LAYOUT_ARTICLE, "/how-to/best": review}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            body = pages.get(self.path)
            self.send_response(200 if body else 404); self.end_headers()
            self.wfile.write((body or "").encode())
        def log_message(self, *a): pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{srv.server_port}/how-to/"
        msgs = []
        recs = run(Fetcher(delay=0, respect_robots=False), base, progress=msgs.append)
        assert [r["name"] for r in recs] == ["Basil"]
        assert any("page type 'review'" in m for m in msgs)
        recs = run(Fetcher(delay=0, respect_robots=False), base, progress=lambda *_: None, page_types=("guide", "review"))
        assert len(recs) == 2
    finally:
        srv.shutdown()


def test_cli_outputs_new_columns(site, tmp_path):
    main([site + "/plants", "--delay", "0", "--min-care", "0", "-o", str(tmp_path)])
    rows = list(csv.DictReader((tmp_path / "plant_data.csv").open(encoding="utf-8-sig")))
    assert {"name", "latin_name", "page_type"} <= set(rows[0])
    sents = list(csv.DictReader((tmp_path / "plant_data_sentences.csv").open(encoding="utf-8-sig")))
    assert {"latin_name", "category", "sentence"} <= set(sents[0])


def test_cli_rejects_unknown_page_type(site):
    import pytest
    with pytest.raises(SystemExit):
        main([site + "/plants", "--page-types", "nonsense"])


# ---- unfiltered 'all pages' dataset next to the clean one ----
def test_all_records_keeps_filtered_pages_with_reason(site):
    allr = []
    kept = run(Fetcher(delay=0), site + "/plants", progress=lambda *_: None, all_records=allr)
    assert kept == []  # clean result unchanged: mock pages are too thin
    assert [r["name"] for r in allr] == ["Rose", "Gorse", "Lavender"]
    assert all(not r["kept"] and "page type" in r["skip_reason"] for r in allr)
    allr = []
    kept = run(Fetcher(delay=0), site + "/plants", progress=lambda *_: None, min_care=0, all_records=allr)
    assert len(kept) == 3 and all(r["kept"] and r["skip_reason"] == "" for r in allr)


def test_cli_writes_clean_and_all_pages(site, tmp_path):
    main([site + "/plants", "--delay", "0", "--min-care", "0", "-o", str(tmp_path / "a")])
    main([site + "/plants", "--delay", "0", "-o", str(tmp_path / "b")])  # default filters drop everything
    a, b = tmp_path / "a", tmp_path / "b"
    assert len(json.loads((a / "plant_data.json").read_text(encoding="utf-8"))) == 3  # clean files unchanged
    assert "kept" not in json.loads((a / "plant_data.json").read_text(encoding="utf-8"))[0]
    clean_cols = next(csv.reader((a / "plant_data.csv").open(encoding="utf-8-sig")))
    assert "kept" not in clean_cols and "latin_alternatives" in clean_cols
    rows = list(csv.DictReader((b / "all_pages" / "plant_data_all.csv").open(encoding="utf-8-sig")))
    assert len(rows) == 3 and rows[0]["kept"] == "False" and rows[0]["skip_reason"]
    assert (b / "plant_data.csv").exists()
    main([site + "/plants", "--delay", "0", "--min-care", "0", "--no-all-pages", "-o", str(tmp_path / "c")])
    assert not (tmp_path / "c" / "all_pages").exists()
