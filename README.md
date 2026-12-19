# PlantScraper

![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Tests](https://img.shields.io/badge/tests-pytest-informational)

**Turn any gardening website into a clean, structured plant-care dataset.**
Give PlantScraper a start URL and it finds the growing guides, strips the noise (menus, ads, prices, promos,
product reviews), splits the text into care topics (watering, soil, pruning, pests…) and exports CSV / JSON / TXT
files that are ready for analysis, search or LLM training.

---

## Table of contents
- [Background](#background)
- [How it works](#how-it-works)
- [Features](#features)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Command-line options](#command-line-options)
- [Output](#output)
- [Knowledge mode](#knowledge-mode-broader-gardening-facts)
- [Use as a library](#use-as-a-library)
- [Project structure](#project-structure)
- [Tests](#tests)
- [Limitations and responsible use](#limitations-and-responsible-use)
- [License and author](#license-and-author)

## Background

PlantScraper was created during a summer internship at **ARTIBEDEDD** (Sfax, Tunisia), an embedded-systems and AI company,
as part of **PlantGuru**: a project to build a plant-care assistant powered by a Large Language Model (LLM). The model needs a
large, varied text corpus about what plants need (watering, light, soil, feeding, pruning, pests, harvest), and gardening
websites are the richest source of it.

**Step 1: semi-automated scraping, one script per site.** The first datasets were collected with hand-written scripts:
BeautifulSoup for static pages and Selenium for pages that need scrolling or clicks. This worked well and produced real
datasets, for example:

| Source type | Tool | Result |
|---|---|---|
| Vegetable growing-guides site | BeautifulSoup | 226 plants × 8 fields (sun, soil pH, bloom time, hardiness zone…) |
| Plant encyclopedia | BeautifulSoup | 2,174 plants × 13 fields (type, family, height, spread, aspect…) |
| A–Z plant directory (JavaScript) | Selenium | 1,339 plants × 12 fields (botanical name, family, soil, pH, hardiness…) |

**The limits of that approach.** Every website has a different HTML structure, so every new source meant writing and
debugging a new script. Pages were processed one after another, and a single complex site could take up to **35 minutes**.
That cannot produce the volume and diversity of text an LLM needs.

**Step 2: one general-purpose tool (this project).** PlantScraper replaces per-site scripts with a single pipeline that
works from structure that nearly every website shares (`<main>`, `<article>`, headings, paragraphs, `rel="next"` links)
plus content rules: what is a growing guide, what is a care sentence, which topic is it about. Point it at a new site and
run it.

## How it works

```mermaid
flowchart TD
    A[Start URL] --> B{Mode}
    B -->|single| E
    B -->|collection| C[Walk listing pages<br/>rel=next / Next link / ?page=N<br/>sitemap fallback if too few links]
    B -->|site| S[Same-domain breadth-first crawl<br/>knowledge dataset]
    C --> D[Collect article links<br/>inside main, skip nav / footer / login]
    D --> E[Fetch page<br/>robots.txt, delay, retries,<br/>JS rendering fallback]
    E --> F[Extract clean text + section headings<br/>main → article → section]
    F --> G[Detect page type<br/>guide · problem · listicle · review ·<br/>media · promo · seasonal · other]
    G --> H{Quality gate<br/>type, plant vocabulary,<br/>care sentences, topics}
    H -->|kept| I[Name + Latin name<br/>care sentences by topic]
    H -->|skipped| J[Reason recorded]
    I --> K[clean dataset<br/>CSV · JSON · TXT]
    I --> L[all_pages/ dataset<br/>kept = True]
    J --> L2[all_pages/ dataset<br/>kept = False + skip_reason]
```

## Features

- **Works from a start URL.** No per-site selectors. Uses generic HTML structure, metadata and JSON-LD.
- **Three modes.** `collection` (paginated listing), `single` (one page) and `site` (same-domain crawl for the knowledge dataset).
- **Page-type detection.** Every page is labelled `guide`, `problem`, `listicle`, `review`, `media`, `promo`, `seasonal`
  or `other`. By default only `guide` and `problem` pages are kept, so reviews, "10 best…" lists, podcasts, ticket
  promos and monthly to-do pages stay out of the plant dataset.
- **Quality gate.** Pages need enough plant vocabulary, enough care sentences and enough different topics.
- **Names.** A common name from the title (`How to grow tomatoes from seed` → `Tomatoes`), a Latin name from italic
  tags, `Botanical name:` labels or `(Genus species)` mentions, and other candidates in `latin_alternatives`.
- **Care topics.** Sentences are filed under watering, sun_light, soil, feeding, pruning, planting_sowing, propagation,
  temperature_frost, pests_diseases and harvest_use. Section headings ("Where to grow", "How to prune", "Pests and
  diseases"…) decide the topic of the sentences below them; keywords are used inside generic sections and to back-fill
  empty topics. Teasers ("Take a look at…"), questions, video blurbs and ambiguous words (`seed`, `bloom`, fruit "rot",
  "place in water") are not filed as advice.
- **Two datasets in one run.** A clean, filtered dataset and an unfiltered `all_pages/` companion with the filter
  verdict and reason for every page, so nothing is lost and you can re-filter without re-crawling.
- **Sitemap fallback.** For listings that load more items with JavaScript, `--sitemap` adds candidate pages from the
  site's sitemap (pre-filtered by URL slug). Default `auto`: only when the listing yields too few pages.
- **Polite crawler.** Honours `robots.txt`, waits between requests, retries with backoff, stays on the start domain.
- **JavaScript pages.** `--render auto` falls back to a headless browser (Playwright) when a page looks like an empty app shell.
- **Tested.** Automated tests with local mock sites in several page layouts, plus unit tests for the rules.

## Installation

Requires Python 3.10 or newer.

```bash
# from the repository folder
pip install -r requirements.txt        # or: pip install .   (adds the `plantscraper` command)
```

Optional extras:

```bash
pip install -e ".[render]" && playwright install chromium   # JavaScript rendering
pip install -e ".[readability]"                              # readability-based fallback extractor
pip install -e ".[semantic]"                                 # zero-shot topic classifier (Hugging Face)
pip install -e ".[all]"                                      # render + readability
```

## Quick start

```bash
# 1. A listing of growing guides: try a small crawl first
python -m plantscraper https://example.com/how-to/grow-plants/ --max-plants 30 -o output   # stops after 30 pages are kept

# 2. Only pages whose title contains "how to grow"
python -m plantscraper https://example.com/how-to/grow-plants/ --max-plants 100 --title-contains "how to grow" -o output

# 3. A single page
python -m plantscraper https://example.com/plants/rose -m single -o output

# 4. Keep other page types as well (everything is also saved in output/all_pages/)
python -m plantscraper https://example.com/gardening/ --page-types all -o output
```

Start from a **section** of a site (for example a guides or plants listing) rather than the homepage. In
`collection` mode the crawler follows links under the start URL's path. The console shows every page and, for skipped
pages, the reason, for example `skipped (page type 'review' (kept: guide, problem))`.

If you installed the package (`pip install .`), you can replace `python -m plantscraper` with `plantscraper`.

## Command-line options

| Option | Meaning |
|---|---|
| `url` | Start URL (required) |
| `-m, --mode` | `collection` (default), `single`, or `site` (knowledge dataset only) |
| `-o, --out` | Output folder (default `output`) |
| `--max-pages N` | Plant mode: listing pages to walk (default 10). Knowledge site mode: pages to crawl (default 100) |
| `--max-plants N` | Stop after N pages have been **kept** (pages rejected by the filters don't count; at most 6× N pages are fetched) |
| `--sitemap {auto,on,off}` | Add candidate pages from the site's sitemap: `auto` (default) only when the listing yields too few, `on` always, `off` never |
| `--max-sitemaps N` | Max sitemap files to download (default 25) |
| `--page-types LIST` | Page types to keep: `guide,problem` (default), any of `listicle,review,media,promo,seasonal,other`, or `all` |
| `--title-contains TEXT` | Keep only pages whose title contains TEXT (repeatable) |
| `--min-care N` | Minimum care sentences per page (default 8). `0` disables all quality filters |
| `--min-topics N` | Minimum distinct care topics (default 3; `problem` pages need 2) |
| `--any-section` | Also follow links outside the start URL's path |
| `--no-all-pages` | Do not write the unfiltered `all_pages/` dataset |
| `--render {auto,on,off}` | JavaScript rendering mode (default `auto`) |
| `--delay S` | Seconds between requests (default 1.0) |
| `--ignore-robots` | Do not read robots.txt (not recommended) |
| `-f, --formats` | Output formats for the plant dataset, default `csv,json,txt` |
| `--dataset {plant,knowledge}` | Dataset type (default `plant`) |
| `--classifier {rules,zero-shot}` | Knowledge dataset topic classifier |
| `--classifier-model NAME` | Hugging Face model for `zero-shot` |
| `--confidence-threshold X`, `--max-topics N` | Zero-shot settings |

## Output

One run writes a **clean** dataset and an **unfiltered** companion:

```
output/
├── plant_data.csv                 one row per page, one column per care topic
├── plant_data_sentences.csv       one row per (page, topic, sentence): ideal for ML / LLM data
├── plant_data.json                everything, including cleaned text lines and section headings
├── plant_data_txt/                one cleaned .txt per page, with ## section headings
└── all_pages/                     every fetched page, filtered or not
    ├── plant_data_all.csv         adds `kept` and `skip_reason` columns
    ├── plant_data_all_sentences.csv
    ├── plant_data_all.json
    └── plant_data_all_txt/
```

**`plant_data.csv` columns:** `name, latin_name, latin_alternatives, page_type, title, url, summary, watering,
sun_light, soil, feeding, pruning, planting_sowing, propagation, temperature_frost, pests_diseases, harvest_use, scraped_at`
(several sentences in one cell are separated by ` | `).

**`plant_data_sentences.csv` columns:** `name, latin_name, category, sentence, url`

Example rows (excerpt from a real run, see [`examples/`](examples)):

| name | latin_name | category | sentence |
|---|---|---|---|
| Sweet peas | Lathyrus odoratus | feeding | Start feeding with a high potash fertiliser, such as tomato food, when flowers appear. |
| Sweet peas | Lathyrus odoratus | planting_sowing | You can sow sweet peas anytime from October to April. |
| Sweet peas | Lathyrus odoratus | pests_diseases | Young sweet pea plants are prone to slug and snail damage. |

`examples/summary.csv` shows what one crawl produced (names, Latin names, page type, source URL and how many sentences
each topic got). Sample sentences belong to their original publishers and are included as a short excerpt only.

Topic labels, plant names and Latin names are heuristic suggestions. Every sentence keeps its source URL so you can
check it.

## Knowledge mode: broader gardening facts

`--dataset knowledge` collects general gardening knowledge (soil, composting, wildlife, lawn care, garden design, tools,
sustainability, pests, seeds…) as individual **facts with provenance**:

```bash
python -m plantscraper https://example.com/gardening/ --dataset knowledge --mode site --max-pages 100 -o knowledge_output
```

It writes `gardening_knowledge.json` (documents and facts), `gardening_knowledge_facts.csv` and
`gardening_knowledge_facts.jsonl`. Each fact keeps its source URL, page title, section heading, topic tags, entity hints
(Latin binomials, measurements), quality flags, a stable ID and `review_status: unreviewed`.

Topics come from a deterministic rule classifier by default. For semantic tagging use `--classifier zero-shot`
(needs the `semantic` extra; the first run downloads a Hugging Face model). Model predictions are not verified
horticultural advice: check `confidence`, `topic_scores` and `quality_flags`.

Clean up an older knowledge export without re-crawling:

```bash
python -m plantscraper.upgrade path/to/gardening_knowledge.json -o knowledge_clean
```

## Use as a library

```python
from plantscraper.fetch import Fetcher
from plantscraper.scraper import run
from plantscraper.storage import save

fetcher = Fetcher(delay=1.0)
everything = []
try:
    records = run(fetcher, "https://example.com/how-to/grow-plants/", mode="collection",
                  max_plants=20, all_records=everything)
finally:
    fetcher.close()

save(records, "output")                       # clean dataset
for r in records:
    print(r["name"], r["latin_name"], r["page_type"], len(r["care_sentences"]))
```

## Project structure

```
plantscraper/
├── plantscraper/
│   ├── cli.py          command-line interface
│   ├── fetch.py        HTTP client: robots.txt, sitemaps, delay, retries, optional JS rendering
│   ├── extract.py      HTML → clean lines, article links, pagination, Latin names
│   ├── structure.py    names, sentence splitting, heading-aware care-topic classification
│   ├── quality.py      page-type detection and quality gate
│   ├── scraper.py      collection / single workflow, sitemap fallback
│   ├── storage.py      CSV, JSON, TXT and JSONL writers
│   ├── knowledge.py    knowledge dataset (facts with provenance, optional zero-shot topics)
│   └── upgrade.py      re-clean an existing knowledge export
├── tests/              pytest suite with local mock sites
├── examples/           small excerpt of real output
├── .github/workflows/  CI (Python 3.10, 3.12, 3.13)
├── pyproject.toml
└── requirements*.txt
```

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The suite runs against local mock gardening sites (pagination, robots.txt, noise removal, several page layouts, page-type
filtering, heading-aware classification, sitemap fallback, the unfiltered dataset, CLI end-to-end, JavaScript rendering) and unit tests for names, topics and quality rules.
JavaScript rendering tests are skipped automatically when Playwright or Chromium is not installed.

## Limitations and responsible use

- PlantScraper cannot, and does not try to, bypass logins, paywalls, CAPTCHAs, anti-bot systems or `robots.txt`.
- Infinite-scroll or "load more" listings, PDFs and content hidden behind interactions may need a dedicated adapter.
  `--sitemap` helps when a listing returns few links; `--render on` or other section URLs are further options.
- Page types, plant names, Latin names and topics are **heuristic**. They are suggestions, not botanical verification.
  Review uncertain records and do not infer care requirements that a page does not state.
- Results depend on how a site is built. Start with a small `--max-plants`, read the skipped-page reasons and check the
  output before a large crawl.
- Scraped text belongs to its publishers. Check each site's terms of service and copyright before using or
  redistributing data, keep the delay generous, and keep source URLs with the data.

## License and author

Released under the [MIT License](LICENSE).

Created by **[Edam Koubaa](https://github.com/EdamK2)** during a summer internship at ARTIBEDEDD for the PlantGuru project.
