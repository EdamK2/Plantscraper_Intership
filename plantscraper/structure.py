"""Turn raw page lines into a structured plant record (name, summary, care categories)."""
import re

CATEGORIES = {
    "watering": r"\b(water\w*|irrigat\w*|drought\w*|dry out|moist\w*|soak\w*)\b",
    "sun_light": r"\b(sun|sunny|sunlight|full sun|part(?:ial)? shade|dappled|shade\w*|shady|"
                 r"south-facing|north-facing|west-facing|east-facing|bright light|indirect light|"
                 r"direct light|low light|exposed|sheltered)\b",
    "soil": r"\b(soil|compost|loam|clay|sandy|well-drained|free-draining|drainage|ph|peat|mulch\w*|grit)\b",
    "feeding": r"\b(feed\w*|fertili[sz]\w*|nutrient\w*|potash|tomato feed)\b",
    "pruning": r"\b(prun\w*|trim\w*|deadhead\w*|cut back|cutting back|clip\w*)\b",
    "planting_sowing": r"\b(sow\w*|plant out|planting|plant (?:it |them )?in|repot\w*|transplant\w*|"
                       r"germinat\w*|spacing|harden(?:ing)? off|plant at)\b",
    "propagation": r"\b(propagat\w*|cuttings?|divid\w*|division|layering|offsets?|semi-ripe|softwood|"
                   r"root(?:ed|ing)? (?:cuttings?|in)|from seed)\b",
    "temperature_frost": r"\b(frost\w*|hardy|half-hardy|tender|overwinter\w*|fleece|temperatures?|"
                         r"cold|freez\w*|(?:in|over|during|through) winter|winter (?:care|protection)|protect\w* (?:from|against|over))\b",
    "pests_diseases": r"\b(pests?|aphids?|slugs?|snails?|vine weevil|mildew|(?:root|crown|stem|bud|botrytis|grey|gray|black|brown|soft) rot|"
                      r"blight|diseases?|"
                      r"fung\w*|scale insects?|caterpillars?|red spider mite|lily beetle|whitefly)\b",
    "harvest_use": r"\b(harvest\w*|picking|pick (?:any|all|the|them|fruits?|regularly|when|once|as)|edible|cut flowers?|"
                   r"for cutting|ready to (?:pick|harvest|eat))\b",
}
_COMPILED = {k: re.compile(v, re.I) for k, v in CATEGORIES.items()}
MAX_CATEGORIES = 2  # a sentence is filed under its strongest topics only
_NAME = re.compile(r"^(?:how to )?(?:grow|growing|plant|care for)(?: and care for| & care for| and care| care for)?\s+"
                   r"(?:a |an |the )?(.+?)(?: plants?)?\s*[?!.]*$", re.I)


_TAIL = re.compile(r"\s*(?:\(.*?\)|[:\u2013\u2014|-]\s.*|\s(?:from (?:seed|cuttings?|bulbs?|scratch)|in (?:pots?|containers?|a pot|a greenhouse|"
                   r"your garden|the garden|winter|summer|spring|autumn)|indoors|outdoors|at home|successfully|for beginners)\b.*)$", re.I)
_PREFIX = re.compile(r"^(.+?):\s*(?:how to )?(?:grow|growing|care|plant)\b.*$", re.I)


def plant_name(title):
    """Best-effort common name from a page title ('How to grow tomatoes from seed' -> 'Tomatoes').
    Falls back to the title itself when no growing-guide pattern matches."""
    t = re.sub(r"\s+", " ", title).strip()
    m = _PREFIX.match(t)
    if m:
        t = m.group(1)
    else:
        m = _NAME.match(t)
        if m:
            t = m.group(1)
            for _ in range(3):
                t2 = _TAIL.sub("", t).strip()
                if t2 == t or not t2:
                    break
                t = t2
    t = re.sub(r"\s+plants?$", "", t, flags=re.I) if m else t
    return t[:1].upper() + t[1:]


# abbreviations whose full stop does not end a sentence ("John Innes No. 2", "e.g. loam", "var. alba")
_ABBR = re.compile(r"\b(?:Nos?\.(?=\s*\d)|(?:Mr|Mrs|Ms|Dr|St|approx|cf|var|subsp|ssp|syn|spp|fig|e\.g|i\.e)\.)", re.I)
_DOT = "\u0001"
_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\u2018\u201c'\"(])")


def sentences(lines):
    """Complete sentences only: capitalised, ends with punctuation, 5-60 words."""
    out = []
    for line in lines:
        protected = _ABBR.sub(lambda m: m.group(0)[:-1] + _DOT, line)
        for s in _SPLIT.split(protected):
            s = s.replace(_DOT, ".").strip()
            n = len(s.split())
            if 5 <= n <= 60 and s[0].isupper() and s[-1] in ".!?" and "http" not in s:
                out.append(s)
    return out


# Teaser / navigation-style sentences describe the page, not the plant. They must not be filed as advice.
TEASER = re.compile(
    r"^(?:take a look|find out|read on|read our|discover|here(?:'s| is| are)|check out|keep your|watch|see our|see how|"
    r"learn (?:how|more)|hungry for|looking for|want to|why not|don't miss|in this (?:guide|article|video)|"
    r"we(?:'ve| have) (?:picked|chosen|rounded|tested))\b"
    r"|\b(?:our (?:favourite|favorite|top|best) |video guide|in (?:the|our) video|(?:see|shown|listed|detailed) below)\b|below[.!]$", re.I)


# Video / cross-promotion blurbs and "in our Grow Guide" pointers are about the page, not the plant.
PROMO_BLURB = re.compile(
    r"\b(?:in|from) (?:this|the|our) (?:vintage |short |recent |latest )?(?:clip|video|episode|film)\b"
    r"|\b(?:this|the) (?:clip|video)\b|^here,\s|\ball you need to know\b|\bin our (?:expert |practical |easy )?(?:grow )?guide\b"
    r"|\bfollow our (?:expert )?advice\b|\bour (?:expert|practical) (?:grow )?guide\b", re.I)
# Medicinal / health claims (often about a different plant that shares a name) are not growing advice.
NOT_CARE = re.compile(r"\b(?:alzheimer\w*|adhd|anxiety|dementia|clinical trials?|medicinal|herbal (?:medicine|remed\w+)|"
                      r"traditionally used|used (?:for|to) treat\w*|treat(?:s|ing)? (?:lung|chest|infections?))\b", re.I)


def is_advice(sentence):
    """False for questions, teaser/promo sentences and medicinal claims."""
    return not (sentence.endswith("?") or TEASER.search(sentence) or PROMO_BLURB.search(sentence)
                or NOT_CARE.search(sentence))


# "water" used in a non-watering sense; blanked out before counting keyword hits
_NEUTRAL = re.compile(r"\b(?:jet of water|spray(?:ed)? (?:them |it |plants )?(?:off )?with (?:a )?(?:jet of )?water|"
                      r"(?:in|into) (?:a (?:jar|glass|cup|bowl|pot) of )?water\b|water ?cress|water hyssop|water avens|"
                      r"water butts?|water features?|water lil\w+)", re.I)


def _keyword_categories(s, allowed=None):
    """Categories with the most keyword hits (at most MAX_CATEGORIES), optionally limited to `allowed`."""
    text = _NEUTRAL.sub(" ", s)
    hits = {k: len(rx.findall(text)) for k, rx in _COMPILED.items() if allowed is None or k in allowed}
    top = sorted((k for k, n in hits.items() if n), key=lambda k: -hits[k])
    if not top:
        return []
    best = hits[top[0]]
    return [k for k in top if hits[k] == best][:MAX_CATEGORIES]


def classify(sents):
    """category -> list of sentences. Each sentence goes only under the categories with the most
    keyword hits (at most MAX_CATEGORIES), so one passing word no longer files it everywhere."""
    res = {k: [] for k in CATEGORIES}
    for s in sents:
        if is_advice(s):
            for k in _keyword_categories(s):
                if s not in res[k]:
                    res[k].append(s)
    return res


# Section headings tell us the topic far more reliably than keywords do. First match wins.
# A heading that maps to several categories lets keywords choose between them (default: the first).
HEADING_RULES = [
    (r"\b(?:pests?|diseases?|problems?|troubleshoot\w*|common issues|what'?s wrong|blight|mildew|aphids?|slugs?)\b", ("pests_diseases",)),
    (r"\b(?:prun\w*|trim\w*|deadhead\w*|cut(?:ting)? back)\b", ("pruning",)),
    (r"\b(?:propagat\w*|divid\w*|cuttings?|layering)\b", ("propagation",)),
    (r"\b(?:harvest\w*|picking|uses?|edible|cut flowers?)\b", ("harvest_use",)),
    (r"\b(?:feed\w*|fertili[sz]\w*)\b", ("feeding",)),
    (r"\bwater\w*", ("watering",)),
    (r"\b(?:winter\w*|frost\w*|hardiness|overwinter\w*|protect\w*)\b", ("temperature_frost",)),
    (r"\b(?:where to (?:grow|plant|position|put|place|site)|position\w*|aspect|sun(?:light|ny)?|shade|light)\b", ("sun_light", "soil")),
    (r"\b(?:soil|compost|mulch\w*)\b", ("soil",)),
    (r"\b(?:when to (?:plant|sow)|how to (?:plant|sow)|planting|sowing|sow|repott?\w*|transplant\w*|potting|from seed)\b", ("planting_sowing",)),
]
_HEADING_RULES = [(re.compile(p, re.I), c) for p, c in HEADING_RULES]


def heading_categories(heading):
    """Categories a section heading points to, or None when it is generic ('How to grow X')."""
    for rx, cats in _HEADING_RULES:
        if rx.search(heading):
            return cats
    return None


def _hits(s, cat):
    return len(_COMPILED[cat].findall(_NEUTRAL.sub(" ", s)))


def _section_choice(s, cats):
    """Category for a sentence inside a section whose heading points to `cats`.
    The heading wins, unless the sentence has no keyword for it but clearly (2+ hits) belongs elsewhere."""
    if len(cats) > 1:
        return _keyword_categories(s, cats)[:1] or [cats[0]]
    if _hits(s, cats[0]) == 0:
        other = _keyword_categories(s)
        if other and _hits(s, other[0]) >= 2:
            return other
    return [cats[0]]


def classify_lines(lines, headings):
    """Heading-aware classification. `headings` = [(line_index, level)]. Sentences under a recognised
    heading are filed by that heading (sub-headings inherit it); everything else falls back to keywords.
    A topic that ends up empty is back-filled from plain keyword matching, so pages with unusual
    headings lose nothing compared with keyword-only classification."""
    levels = dict(headings or [])
    res = {k: [] for k in CATEGORIES}
    stack = []  # (level, categories-or-None)
    seen = []
    for i, line in enumerate(lines):
        if i in levels:
            lvl = levels[i]
            while stack and stack[-1][0] >= lvl:
                stack.pop()
            cats = heading_categories(line) or (stack[-1][1] if stack else None)
            stack.append((lvl, cats))
            continue
        cats = stack[-1][1] if stack else None
        for s in sentences([line]):
            if not is_advice(s):
                continue
            seen.append(s)
            for k in (_section_choice(s, cats) if cats else _keyword_categories(s)):
                if s not in res[k]:
                    res[k].append(s)
    fallback = classify(seen)
    for k in CATEGORIES:
        if not res[k]:
            res[k] = fallback[k]
    return res


def summary(lines, title, max_sentences=2):
    """First descriptive sentences of the page (skips byline/date/very short lines)."""
    for line in lines:
        low = line.lower()
        if line == title or len(line.split()) < 12 or low.startswith(("published", "updated", "by ")):
            continue
        good = [x for x in sentences([line]) if not x.endswith("?") and not TEASER.search(x)
                and not PROMO_BLURB.search(x)]
        if good:
            return " ".join(good[:max_sentences])
    return ""
