"""Gardening knowledge extraction with provenance, quality signals and optional zero-shot topics.

The default classifier is lightweight and deterministic. For stronger semantic
classification install the `semantic` extra and select `--classifier zero-shot`.
Original passages are always retained; predictions are explicitly marked as such.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, deque
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse, urldefrag

from bs4 import BeautifulSoup

TOPIC_DESCRIPTIONS = {
    "plant_identification": "identifying plants, botanical names, species, cultivars and plant characteristics",
    "plant_care": "general plant care and growing requirements",
    "watering_irrigation": "watering schedules, irrigation, drainage, drought and soil moisture",
    "soil_growing_media": "soil types, soil health, potting mixes, growing media, pH and soil preparation",
    "sunlight_shade": "sunlight exposure, shade, light levels and plant positioning",
    "fertilizers_nutrients": "fertilizers, plant food, manure and nutrients such as nitrogen phosphorus and potassium",
    "seeds_germination": "sowing seeds, seed storage, seed treatment and germination",
    "planting_transplanting": "planting, transplanting, repotting, spacing and planting depth",
    "propagation": "propagating plants using cuttings, division, layering, grafting, bulbs or rhizomes",
    "pruning_training": "pruning, trimming, deadheading, staking and training plants",
    "pests_diseases": "plant pests, insects, weeds that damage plants, diseases, fungi and plant disorders",
    "weeds_invasive_species": "weed management, invasive species and weed control",
    "harvesting_storage": "harvesting, picking, crop yield, curing and storing garden produce",
    "lawn_turf": "lawn establishment, grass care, mowing, turf and lawn renovation",
    "composting_recycling": "composting, compost ingredients, decomposition, wormeries and garden waste recycling",
    "wildlife_biodiversity": "wildlife, pollinators, birds, beneficial insects, habitats and biodiversity in gardens",
    "garden_design_landscaping": "garden planning, garden design, borders, landscaping, raised beds and containers",
    "tools_equipment": "gardening tools, machinery, greenhouses, cold frames and equipment",
    "climate_seasonality": "climate, weather, frost, hardiness, seasonal timing and winter protection",
    "plant_safety_toxicity": "plant toxicity, poisonous plants, pet safety, child safety and skin irritation",
    "sustainable_gardening": "sustainable, organic, peat-free, water-wise and environmentally friendly gardening",
    "garden_problem_solving": "diagnosing and solving common gardening problems and plant growing failures",
    "general_gardening": "general gardening information that does not fit another specific topic",
}

# Deterministic fallback: conservative phrase patterns, not semantic proof.
TOPIC_PATTERNS = {
    "plant_identification": r"\b(botanical name|scientific name|common name|species|cultivar|variety|genus)\b",
    "plant_care": r"\b(care for|care of|growing conditions|grow(?:ing)?|plant care)\b",
    "watering_irrigation": r"\b(water(?:ing)?|irrigat\w*|drip irrigation|drought|moisture|waterlogged)\b",
    "soil_growing_media": r"\b(soil|potting mix|growing medium|loam|clay|sandy|peat|substrate|pH)\b",
    "sunlight_shade": r"\b(sunlight|sunny|full sun|partial shade|shade|light requirements|exposure)\b",
    "fertilizers_nutrients": r"\b(fertili[sz]\w*|feed(?:ing)?|nutrient\w*|nitrogen|phosphorus|potassium|NPK|manure)\b",
    "seeds_germination": r"\b(seed(?:s|ling)?|germinat\w*|sow(?:ing)?|stratification|scarification|seed tray)\b",
    "planting_transplanting": r"\b(plant(?:ing)? out|transplant\w*|repot\w*|spacing|planting depth|planting hole)\b",
    "propagation": r"\b(propagat\w*|cuttings?|division|layering|graft\w*|offsets?|rhizomes?|bulbs?)\b",
    "pruning_training": r"\b(prun\w*|deadhead\w*|trim(?:ming)?|cut back|espalier|staking|trellis|training)\b",
    "pests_diseases": r"\b(pest\w*|disease\w*|aphid\w*|mildew|blight|rot\b|canker|fung\w*|weevil|slugs?|snails?|whitefly)\b",
    "weeds_invasive_species": r"\b(weed\w*|invasive species|invasive plant|herbicide)\b",
    "harvesting_storage": r"\b(harvest\w*|pick(?:ing)?|crop yield|curing|storage|preserv\w*)\b",
    "lawn_turf": r"\b(lawn|turf|mow(?:ing)?|scarif(?:y|ying)|aerat(?:e|ion)|grass seed)\b",
    "composting_recycling": r"\b(compost(?:ing)?|wormery|vermicompost|green waste|brown waste|mulch pile|decomposition)\b",
    "wildlife_biodiversity": r"\b(pollinat\w*|pollinator\w*|wildlife|biodiversity|bird(?:s)?|bee(?:s)?|butterfl(?:y|ies)|habitat)\b",
    "garden_design_landscaping": r"\b(border(?:s)?|landscap\w*|garden design|container garden|raised bed|pathway|hardscap\w*)\b",
    "tools_equipment": r"\b(tool(?:s)?|spade|trowel|secateurs|pruner|mower|greenhouse|cold frame|irrigation system)\b",
    "climate_seasonality": r"\b(frost|hardy|temperature|climate|heatwave|winter protection|overwinter|seasonal|first frost)\b",
    "plant_safety_toxicity": r"\b(toxic\w*|poison\w*|pet-safe|child-safe|irritat\w*|allergenic)\b",
    "sustainable_gardening": r"\b(sustainable|organic gardening|peat-free|waterwise|rainwater|no-dig|permaculture|carbon footprint)\b",
    "garden_problem_solving": r"\b(problem|troubleshoot\w*|why is my|what's wrong|wilting|yellow leaves|not flowering|failing to)\b",
}
_COMPILED = {k: re.compile(v, re.I) for k, v in TOPIC_PATTERNS.items()}
_NOISE = ["script", "style", "noscript", "nav", "header", "footer", "aside", "form",
          "svg", "iframe", "button", "input", "select", "textarea"]
_BLOCKS = {"p", "li", "blockquote", "dd", "dt", "figcaption"}
_SPACE = re.compile(r"\s+")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“])")
_BOILERPLATE = re.compile(
    r"^(?:advertisement|advert|subscribe(?:\s|$)|sign up(?:\s|$)|newsletter|"
    r"share (?:this|on)|follow us|read more|click here|shop now|buy now|"
    r"get our newsletter|you may also like|related articles|more from|"
    r"this content is for subscribers|already have an account)\b", re.I
)
_LATIN_BINOMIAL = re.compile(r"\b([A-Z][a-z]{2,})\s+([a-z]{3,})(?:\s+(?:subsp\.|var\.)\s+[a-z]{3,})?\b")
_NON_GENUS_WORDS = {"Christmas", "The", "Check", "All", "Some", "Want", "Once", "These", "They", "While", "However", "Again", "Plants", "Garden", "Buy", "Read", "Our", "This", "You", "He", "She", "It"}
_MEASURE = re.compile(r"\b\d+(?:\.\d+)?\s?(?:mm|cm|m|inches?|°[CF]|weeks?|months?|years?)\b", re.I)


def _clean(text: str) -> str:
    return _SPACE.sub(" ", text or "").strip()


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def _sentences(text: str) -> list[str]:
    # Preserve abbreviations commonly found in gardening prose.
    text = re.sub(r"\b(e\.g|i\.e|etc|Dr|Mr|Mrs)\.\s", r"\1<prd> ", text)
    parts = _SENTENCE.split(text)
    return [_clean(p.replace("<prd>", ".")) for p in parts if _clean(p)]


def _walk_jsonld(soup: BeautifulSoup) -> list:
    values = []
    for node in soup.find_all("script", type="application/ld+json"):
        try:
            obj = json.loads(node.string or node.get_text())
            values.extend(obj if isinstance(obj, list) else [obj])
        except (ValueError, TypeError):
            continue
    return values


def _meta(soup: BeautifulSoup, name: str) -> str | None:
    node = soup.find("meta", attrs={"name": name}) or soup.find("meta", attrs={"property": name})
    return _clean(node.get("content")) if node and node.get("content") else None


def _page_type(title: str, url: str, jsonld: list) -> str:
    types = []
    def visit(x):
        if isinstance(x, dict):
            t = x.get("@type", [])
            types.extend(t if isinstance(t, list) else [t])
            for v in x.values():
                if isinstance(v, (dict, list)): visit(v)
        elif isinstance(x, list):
            for v in x: visit(v)
    visit(jsonld)
    joined = " ".join(map(str, types)).lower()
    if "product" in joined: return "product_page"
    if "recipe" in joined: return "recipe"
    if "howto" in joined or re.search(r"\bhow[- ]to\b", title, re.I): return "how_to_guide"
    if "discussion" in joined or "forum" in url.lower(): return "discussion"
    if re.search(r"\b(plant profile|how to grow|growing guide|plant care)\b", title, re.I): return "plant_profile_or_care_guide"
    return "gardening_article"


def _classify_rules(sentence: str) -> tuple[list[str], dict[str, float]]:
    hits = [topic for topic, rx in _COMPILED.items() if rx.search(sentence)]
    if not hits:
        hits = ["general_gardening"]
    # Rules are not calibrated probabilities; scores are intentionally omitted.
    return hits, {}


class ZeroShotTopicClassifier:
    """Optional Hugging Face zero-shot classifier; lazily loads the model."""
    def __init__(self, model: str = "valhalla/distilbart-mnli-12-1", threshold: float = 0.35,
                 max_labels: int = 3):
        self.model, self.threshold, self.max_labels = model, threshold, max_labels
        self._pipe = None

    def classify(self, sentence: str) -> tuple[list[str], dict[str, float]]:
        if self._pipe is None:
            try:
                from transformers import pipeline
            except ImportError as exc:
                raise RuntimeError("Install the semantic extra: pip install 'plantscraper[semantic]'") from exc
            self._pipe = pipeline("zero-shot-classification", model=self.model)
        labels = list(TOPIC_DESCRIPTIONS)
        result = self._pipe(sentence, candidate_labels=[TOPIC_DESCRIPTIONS[k] for k in labels],
                            multi_label=True)
        scores_by_desc = dict(zip(result["labels"], result["scores"]))
        scores = {k: float(scores_by_desc.get(TOPIC_DESCRIPTIONS[k], 0.0)) for k in labels}
        selected = [k for k, score in sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
                    if score >= self.threshold][:self.max_labels]
        if not selected:
            selected = ["general_gardening"]
        elif "general_gardening" in selected and len(selected) > 1:
            selected.remove("general_gardening")
        return selected, scores


def _content_kind(sentence: str) -> str:
    s = sentence.strip()
    if "?" in s and not re.search(r"\b(?:how to|whether|if)\b", s, re.I):
        return "question"
    if re.search(r"\b(?:buy now|shop now|subscribe|sign up|discount|offer ends|use code)\b", s, re.I):
        return "promotional"
    if re.search(r"\b(?:you should|make sure|try to|remember to|water|prune|sow|plant|remove|apply|add)\b", s, re.I):
        return "instruction_or_recommendation"
    if re.search(r"\b(?:is|are|contains|produces|grows|prefers|requires|helps|can|may)\b", s, re.I):
        return "descriptive_or_factual"
    return "other"


def _extract_entities(sentence: str) -> dict:
    latin = _LATIN_BINOMIAL.search(sentence)
    candidate = latin.group(0) if latin and latin.group(1) not in _NON_GENUS_WORDS else None
    return {
        "scientific_names": [candidate] if candidate else [],
        "measurements": _MEASURE.findall(sentence),
    }


def extract_page(html: str, url: str, classifier: str = "rules", classifier_model: str | None = None,
                 confidence_threshold: float = 0.35, max_topics: int = 3) -> dict:
    if not html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    title = _clean(h1.get_text(" ", strip=True)) if h1 else _clean(soup.title.get_text(" ", strip=True) if soup.title else "")
    canonical = soup.find("link", rel=lambda x: x and "canonical" in x)
    canonical_url = urljoin(url, canonical.get("href")) if canonical and canonical.get("href") else url
    structured = _walk_jsonld(soup)
    description = _meta(soup, "description") or _meta(soup, "og:description")

    # Remove non-content areas and explicitly exclude headings from fact generation.
    for tag in list(soup.find_all(_NOISE)):
        if tag.parent is not None:
            tag.decompose()
    main = soup.find("article") or soup.find("main") or soup.find(attrs={"role": "main"}) or soup.body or soup
    # Prefer article body; exclude likely recommendation, related-content and paywall modules.
    for tag in list(main.find_all(True)):
        # A parent may already have removed this descendant from the tree.
        if tag.parent is None or tag.name is None:
            continue
        classes = " ".join(tag.get("class", [])) if tag.get("class") else ""
        ident = str(tag.get("id", ""))
        marker = f"{classes} {ident}".lower()
        if re.search(r"(related|recommend|promo|advert|newsletter|paywall|subscribe|social|share|author-bio)", marker):
            tag.decompose()
    blocks = []
    seen_blocks = set()
    for el in main.find_all(list(_BLOCKS)):
        if any(parent.name in _BLOCKS for parent in el.parents if parent is not main):
            continue
        text = _clean(el.get_text(" ", strip=True))
        norm = _norm(text)
        if len(text) < 40 or len(text.split()) < 7 or not norm or norm in seen_blocks:
            continue
        if _BOILERPLATE.search(text) or text.casefold() == title.casefold():
            continue
        if re.match(r"^(?:by\s+[A-Z]|published|updated|last reviewed|image credit|photo credit)\b", text, re.I):
            continue
        seen_blocks.add(norm)
        heading = None
        for prev in el.find_all_previous(["h2", "h3", "h4"], limit=5):
            if prev.find_parent("article") == main or prev.find_parent("main") == main:
                heading = _clean(prev.get_text(" ", strip=True))
                break
        blocks.append({"text": text, "section_heading": heading, "block_type": el.name})

    # Optional generic readability fallback for sites with unusual HTML structures.
    if not blocks:
        try:
            import trafilatura
            extracted = trafilatura.extract(str(soup), include_comments=False, include_tables=True,
                                             favor_precision=True)
            if extracted and len(extracted.strip()) >= 100:
                blocks = [{"text": _clean(part), "section_heading": None, "block_type": "readability_fallback"}
                          for part in re.split(r"\n+", extracted) if len(part.strip()) >= 80]
        except ImportError:
            pass

    # Last-resort generic text fallback.
    if not blocks:
        text = _clean(main.get_text(" ", strip=True))
        if len(text) >= 100 and text.casefold() != title.casefold():
            blocks = [{"text": text, "section_heading": None, "block_type": "fallback"}]

    topic_classifier = None
    if classifier == "zero-shot":
        topic_classifier = ZeroShotTopicClassifier(classifier_model or "valhalla/distilbart-mnli-12-1",
                                                   confidence_threshold, max_topics)
    elif classifier != "rules":
        raise ValueError("classifier must be 'rules' or 'zero-shot'")

    facts, seen_facts = [], set()
    for block in blocks:
        for sentence in _sentences(block["text"]):
            if len(sentence.split()) < 7 or len(sentence) < 40:
                continue
            if _BOILERPLATE.search(sentence) or sentence.casefold() == title.casefold():
                continue
            norm = _norm(sentence)
            if norm in seen_facts:
                continue
            seen_facts.add(norm)
            if topic_classifier:
                topics, scores = topic_classifier.classify(sentence)
                confidence = max((scores.get(t, 0.0) for t in topics), default=None)
                method = "huggingface_zero_shot"
            else:
                topics, scores = _classify_rules(sentence)
                confidence, method = None, "keyword_rules"
            fact_hash = hashlib.sha256(norm.encode()).hexdigest()[:20]
            fact_id = hashlib.sha1((canonical_url + "|" + fact_hash).encode()).hexdigest()[:16]
            quality_flags = []
            if topics == ["general_gardening"]: quality_flags.append("needs_topic_review")
            if _content_kind(sentence) == "other": quality_flags.append("content_kind_uncertain")
            facts.append({
                "fact_id": fact_id,
                "text": sentence,
                "normalized_text": norm,
                "content_kind": _content_kind(sentence),
                "topics": topics,
                "topic_scores": scores,
                "entities": _extract_entities(sentence),
                "section_heading": block["section_heading"],
                "source": {"url": canonical_url, "page_title": title},
                "extraction_method": method,
                "confidence": confidence,
                "quality_flags": quality_flags,
                "review_status": "unreviewed",
            })

    return {
        "document_id": hashlib.sha1(canonical_url.encode()).hexdigest()[:16],
        "document": {"url": canonical_url, "title": title, "description": description,
                     "page_type": _page_type(title, canonical_url, structured),
                     "domain": urlparse(canonical_url).netloc.lower()},
        "structured_metadata": structured,
        "facts": facts,
        "extracted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def discover_internal_links(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in list(soup.find_all(_NOISE)):
        if tag.parent is not None:
            tag.decompose()
    base = urlparse(base_url)
    root = soup.find("main") or soup.find("article") or soup.find(attrs={"role": "main"}) or soup.body or soup
    found, seen = [], set()
    for a in root.find_all("a", href=True):
        url = urldefrag(urljoin(base_url, a["href"].strip()))[0]
        p = urlparse(url)
        if p.scheme not in {"http", "https"} or p.netloc.lower() != base.netloc.lower():
            continue
        if re.search(r"/(login|cart|checkout|search|tag|category|author|about|contact|privacy|terms)(/|$)", p.path, re.I):
            continue
        if p.path.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf", ".zip")):
            continue
        normalized = url.rstrip("/")
        if normalized == base_url.rstrip("/") or normalized in seen:
            continue
        seen.add(normalized)
        found.append(url)
    return found


def crawl_knowledge(fetcher, start_url: str, max_pages: int = 50, classifier: str = "rules",
                    classifier_model: str | None = None, confidence_threshold: float = 0.35,
                    max_topics: int = 3) -> list[dict]:
    """Breadth-first, same-domain crawl from a user-supplied starting URL."""
    queue, seen, docs = deque([start_url]), set(), []
    domain = urlparse(start_url).netloc.lower()
    while queue and len(seen) < max_pages:
        url = queue.popleft()
        if url in seen:
            continue
        seen.add(url)
        html = fetcher.get(url)
        if not html:
            continue
        doc = extract_page(html, url, classifier, classifier_model, confidence_threshold, max_topics)
        if doc and len(doc["facts"]) >= 2:
            docs.append(doc)
        for link in discover_internal_links(html, url):
            if urlparse(link).netloc.lower() == domain and link not in seen and len(seen) + len(queue) < max_pages * 3:
                queue.append(link)
    return docs
