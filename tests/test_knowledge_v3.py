from plantscraper.knowledge import extract_page, discover_internal_links


def test_v3_excludes_title_and_promotional_blocks_and_dedupes():
    html = """
    <html><head><title>Composting at home</title>
    <meta name="description" content="A guide to home composting"></head>
    <body><nav><a href="/login">Login</a></nav>
    <article>
      <h1>Composting at home</h1>
      <h2>Getting started</h2>
      <p>Compost piles need a balance of green and brown materials to decompose efficiently.</p>
      <p>Compost piles need a balance of green and brown materials to decompose efficiently.</p>
      <p>Subscribe to our newsletter for more gardening tips and advice today.</p>
      <h2>Moisture</h2>
      <p>Keep the compost moist but not waterlogged, because microorganisms need water to break down organic matter.</p>
      <p>Lavandula angustifolia prefers a sunny position and well-drained soil in the garden.</p>
      <div class="related-articles"><p>Buy now and read our other articles about garden tools and equipment today.</p></div>
    </article></body></html>
    """
    doc = extract_page(html, "https://example.test/composting")
    texts = [f["text"] for f in doc["facts"]]
    assert "Composting at home" not in texts
    assert len(texts) == 3
    assert not any(t.lower().startswith("subscribe") for t in texts)
    assert not any("Buy now" in t for t in texts)
    compost = next(f for f in doc["facts"] if f["text"].startswith("Compost piles"))
    assert compost["topics"] == ["composting_recycling"]
    assert compost["section_heading"] == "Getting started"
    lavender = next(f for f in doc["facts"] if f["text"].startswith("Lavandula"))
    assert lavender["entities"]["scientific_names"] == ["Lavandula angustifolia"]
    assert lavender["source"]["url"] == "https://example.test/composting"


def test_v3_adds_quality_metadata_and_preserves_original_text():
    html = """
    <article><h1>Garden soil guide</h1>
    <p>Healthy garden soil contains organic matter that supports beneficial organisms and plant roots.</p>
    <p>Water newly planted trees deeply during their first growing season to help roots establish.</p>
    </article>
    """
    doc = extract_page(html, "https://example.test/soil")
    assert len(doc["facts"]) == 2
    for fact in doc["facts"]:
        assert fact["text"]
        assert fact["normalized_text"]
        assert fact["content_kind"] in {
            "question", "promotional", "instruction_or_recommendation",
            "descriptive_or_factual", "other"
        }
        assert fact["review_status"] == "unreviewed"
        assert fact["extraction_method"] == "keyword_rules"
        assert fact["confidence"] is None


def test_discover_links_only_same_domain_and_skips_noise():
    html = """
    <main>
      <a href="/compost">Compost</a>
      <a href="https://other.test/garden">External</a>
      <a href="/image.jpg">Image</a>
      <a href="/privacy">Privacy</a>
    </main>
    <footer><a href="/footer-link">Footer</a></footer>
    """
    links = discover_internal_links(html, "https://example.test/guides")
    assert links == ["https://example.test/compost"]



def test_upgrade_existing_v2_export_removes_title_and_duplicate():
    from plantscraper.upgrade import upgrade_documents
    docs = [{
        "document": {"url": "https://x.test/a", "title": "A garden guide"},
        "facts": [
            {"fact_id": "1", "text": "A garden guide", "topics": ["general_gardening"]},
            {"fact_id": "2", "text": "Compost improves soil structure and supports healthy plant growth.", "topics": ["general_gardening"]},
            {"fact_id": "3", "text": "Compost improves soil structure and supports healthy plant growth.", "topics": ["soil_growing_media"]},
            {"fact_id": "4", "text": "Subscribe to our newsletter for gardening updates today.", "topics": ["general_gardening"]},
        ],
    }]
    result, report = upgrade_documents(docs)
    assert len(result[0]["facts"]) == 1
    fact = result[0]["facts"][0]
    assert fact["legacy_topics"] == ["general_gardening"]
    assert fact["topics"] == ["soil_growing_media", "composting_recycling"]
    assert fact["duplicate_group_id"]
    assert report["removed_title_facts"] == 1
    assert report["removed_within_document_duplicates"] == 1
    assert report["removed_boilerplate_facts"] == 1
