"""Decide what kind of page this is and whether it is real plant-care content.

Every record gets a ``page_type``; by default only ``guide`` and ``problem`` pages are kept, so
reviews, listicles, podcasts, promos and seasonal to-do pages no longer end up in a plant dataset.
All rules use generic title / URL / content signals (no site-specific selectors).
"""
import re
from urllib.parse import urlparse

PAGE_TYPES = ("guide", "problem", "listicle", "review", "media", "promo", "seasonal", "other")
DEFAULT_TYPES = ("guide", "problem")

_NUM = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty)"
_MONTH = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"

MEDIA_SEGMENTS = {"podcast", "podcasts", "video", "videos", "webinar", "webinars", "gallery", "galleries"}
REVIEW_SEGMENTS = {"review", "reviews", "buying-guide", "buying-guides", "product-guides", "product-guide",
                   "shop", "store", "deals", "best-buys"}
MEDIA = re.compile(r"\b(podcast|episode|webinar|conversations?|watch)\b", re.I)
REVIEW = re.compile(r"\b(reviews?|reviewed|tested|buying guide|vs\.?|versus|compared)\b", re.I)
# Commercial / promotional wording only. No topic words (a "Christmas tree" or "trend" can be a real guide).
PROMO = re.compile(r"(2-for-1|\b(?:free |day |garden )?entry\b|\btickets?\b|\bgifts?\b|\bdeals?\b|"
                   r"\bgiveaway|\bcompetition|\bnewsletter|\bquiz\b|\bsubscribe|\bdiscount|\bsale\b|\bvouchers?\b|\boffers?\b)", re.I)
LISTICLE = re.compile(rf"(^{_NUM}\s|\b{_NUM}\s+(?:of the\s+)?(?:best|top|plants|ways|tips|mistakes|things|trees|"
                      rf"shrubs|flowers|crops|ideas|reasons)\b|^(?:the\s+)?best\b|\bnames?\b.*\bplants\b|\bplants\b.*\bnames\b)", re.I)
SEASONAL = re.compile(rf"(^{_MONTH}$|\b(?:jobs|what to do|to do list|to-do)\b|\b(?:in|for)\s+{_MONTH}\b|"
                      rf"\b{_MONTH}\s+(?:garden|jobs|tasks))", re.I)
PROBLEM = re.compile(r"\b(how to (?:get rid|deal with|treat|control|prevent|stop|tackle|kill|identify|spot|"
                     r"save|revive|fix|manage|avoid)|pests?|diseases?|problems?|why (?:is|are|do|does)|"
                     r"what's wrong|fungus gnats?|blight|mildew)\b", re.I)
GUIDE = re.compile(r"\b(how to (?:grow|care|plant|sow|prune|propagate|water|feed|repot|harvest|overwinter)|"
                   r"grow(?:ing)?\b|care for|plant profile|plant care|caring for)\b", re.I)
GUIDE_HINT = GUIDE  # backwards compatible name

PLANT_WORDS = re.compile(r"\b(plants?|leaves|leaf|roots?|flowers?|shrubs?|seedlings?|stems?|bulbs?|seeds?|"
                         r"trees?|crops?|cuttings?)\b", re.I)


def _slug(url):
    return urlparse(url).path.rstrip("/").rsplit("/", 1)[-1].replace("-", " ").replace("_", " ")


def page_type(title, url):
    """Classify a page as guide / problem / listicle / review / media / promo / seasonal / other."""
    path_segments = {s for s in urlparse(url).path.lower().split("/") if s}
    slug = _slug(url)
    t = re.sub(r"\s+", " ", title or "").strip()
    if path_segments & MEDIA_SEGMENTS or MEDIA.search(t):
        return "media"
    if path_segments & REVIEW_SEGMENTS or REVIEW.search(t):
        return "review"
    if PROMO.search(t) or PROMO.search(slug):
        return "promo"
    has_guide = bool(GUIDE.search(t))
    if LISTICLE.search(t) and not (has_guide and not re.search(rf"^{_NUM}\s", t, re.I)):
        return "listicle"
    if SEASONAL.search(t) and not has_guide:
        return "seasonal"
    if PROBLEM.search(t):
        return "problem"
    if has_guide:
        return "guide"
    return "other"


def plant_signal(lines):
    """How many plant-related words the page text contains (cheap relevance check)."""
    return sum(len(PLANT_WORDS.findall(l)) for l in lines)


def care_count(record):
    return len(record["care_sentences"])


def is_guide(record, min_care=8, min_topics=3, allowed_types=DEFAULT_TYPES, min_plant_signal=5):
    """Return (ok, reason). Keeps a page only when its type is allowed, it mentions enough plant
    vocabulary, and it has enough care sentences spread over enough topics."""
    ptype = record.get("page_type") or page_type(record["title"], record["url"])
    if ptype not in allowed_types:
        return False, f"page type '{ptype}' (kept: {', '.join(allowed_types)})"
    if record.get("plant_signal") is not None and record["plant_signal"] < min_plant_signal:
        return False, f"not about plants (only {record['plant_signal']} plant-related words)"
    n = care_count(record)
    if n < min_care:
        return False, f"only {n} care sentences (< {min_care})"
    topics = sum(1 for v in record["categories"].values() if v)
    needed = min(min_topics, 2) if ptype == "problem" else min_topics
    if topics < needed:
        return False, f"only {topics} care topics (< {needed})"
    return True, ""
