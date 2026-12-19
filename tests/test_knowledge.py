from plantscraper.knowledge import extract_page, discover_internal_links


def test_fact_level_gardening_knowledge_and_provenance():
    html = """<html><head><title>Composting at Home</title></head><body>
    <nav><a href='/login'>Login</a><a href='/shop'>Shop</a></nav>
    <main><h1>Composting at Home</h1>
    <p>Compost improves soil structure and helps retain moisture in garden beds.</p>
    <p>Mix green materials such as grass clippings with brown materials such as dry leaves.</p>
    <p>Turn the compost pile regularly to introduce oxygen and support decomposition.</p>
    </main></body></html>"""
    doc = extract_page(html, "https://example.org/composting")
    assert doc["document"]["title"] == "Composting at Home"
    assert len(doc["facts"]) == 3
    assert all(f["source"]["url"] == "https://example.org/composting" for f in doc["facts"])
    assert any("composting_recycling" in f["topics"] for f in doc["facts"])
    assert all(f["review_status"] == "unreviewed" for f in doc["facts"])


def test_link_discovery_ignores_navigation_and_external_links():
    html = """<nav><a href='/nav'>Nav</a></nav><main>
    <a href='/guide/compost'>Compost guide</a><a href='https://other.test/x'>External</a>
    </main>"""
    links = discover_internal_links(html, "https://example.org/start")
    assert links == ["https://example.org/guide/compost"]
