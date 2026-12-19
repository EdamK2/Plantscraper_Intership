# PlantScraper

Collect plant-care text from gardening websites and turn it into clean, categorised datasets
(CSV / JSON / TXT / JSONL) for analysis, search or LLM fine-tuning. Originally built during a summer
internship at ARTIBEDEDD for **PlantGuru**, a plant-care LLM project.

PlantScraper starts from any URL and relies on generic HTML semantics (`main`, `article`, `section`,
headings, paragraphs, lists, `rel=next`, JSON-LD, italic Latin names). There are no per-site selectors.

## Features
- **Two crawl styles** – walk a paginated listing (`collection`), scrape one page (`single`), or crawl a site
  breadth-first on the same domain (`site`, knowledge dataset).
- **Page-type detection** – every page is labelled `guide`, `problem`, `listicle`, `review`, `media`, `promo`,
  `seasonal` or `other`. By default only `guide` and `problem` pages are kept, so product reviews, "best 10…" lists,
  podcasts, ticket promos and monthly to-do pages stay out of your plant dataset.
- **Relevance gate** – pages must also contain enough plant vocabulary, enough care sentences and enough distinct topics.
- **Names** – a common name from the title (`How to grow tomatoes from seed` → `Tomatoes`) and a Latin name from
  italic tags, `Botanical name:` labels or `(Genus species)` parentheses.
- **Care topics** – sentences are sorted into watering, sun_light, soil, feeding, pruning, planting_sowing, propagation,
  temperature_frost, pests_diseases and harvest_use. Teaser sentences ("Take a look at…", questions) and ambiguous
  words (`seed`, `bloom`, fruit `rot`) are not filed as advice.
- **Polite by default** – robots.txt, delay between requests, retries with backoff, same-domain crawling.
- **JavaScript sites** – `--render auto` falls back to Playwright when the response looks like an empty app shell.

## Install
```bash
pip install -r requirements.txt            # or: pip install .   (adds the `plantscraper` command)
pip install -e '.[all]' && playwright install chromium   # optional: JS rendering + readability extras
```
Python 3.10+.

## Usage
```bash
# listing of plant guides -> plant_data.* (keeps guide + problem pages)
python -m plantscraper https://example.com/how-to/grow-plants/ --max-plants 50 -o output

# one page
python -m plantscraper https://example.com/plants/rose -m single

# keep other page types too (inspect what was skipped)
python -m plantscraper https://example.com/gardening/ --page-types all

# broad gardening knowledge (facts with provenance), crawl up to 100 pages of one site
python -m plantscraper https://example.com/gardening/ --dataset knowledge --mode site --max-pages 100 -o knowledge_output
```

### Main options
| Option | Meaning |
|---|---|
| `-m, --mode` | `collection` (default), `single`, `site` (knowledge only) |
| `--max-pages N` | plant mode: listing pages to walk (default 10); knowledge site mode: pages to crawl (default 100) |
| `--max-plants N` | stop after N pages have been **kept** (pages rejected by the filters don't count) |
| `--sitemap auto\|on\|off` | add candidate pages from the site's sitemap. `auto` (default) only when the listing yields too few |
| `--max-sitemaps N` | max sitemap files to download (default 25) |
| `--page-types LIST` | page types to keep, e.g. `guide,problem` (default) or `all` |
| `--title-contains TEXT` | keep only pages whose title contains TEXT (repeatable), e.g. `"how to grow"` |
| `--min-care N` / `--min-topics N` | minimum care sentences (default 8) / topics (default 3, 2 for `problem` pages). `--min-care 0` disables all quality filters |
| `--any-section` | follow links outside the listing's URL path |
| `--render {auto,on,off}` | JavaScript rendering mode |
| `--delay S`, `--ignore-robots`, `-f csv,json,txt` | politeness and output formats |

## Output (plant dataset)
| File | Content |
|---|---|
| `plant_data.csv` | one row per page: `name, latin_name, page_type, title, url, summary`, one column per care topic, `scraped_at` |
| `plant_data_sentences.csv` | one row per (page, topic, sentence) – ideal for ML / LLM datasets |
| `plant_data.json` | everything, including `categories`, `care_sentences`, `plant_signal` and the cleaned `lines` |
| `plant_data_txt/` | one cleaned `.txt` per page |

Skipped pages are printed with the reason, e.g. `skipped (page type 'review' (kept: guide, problem))`.
See [`examples/`](examples) for real output files, including one with every page type for inspection.

### Knowledge dataset (`--dataset knowledge`)
Writes `gardening_knowledge.json` (documents + facts), `gardening_knowledge_facts.csv` and `gardening_knowledge_facts.jsonl`.
Each fact keeps its source URL, page title, section heading, topic tags, entity hints (Latin binomials, measurements),
quality flags, a stable ID and a `review_status` of `unreviewed`.

Topics use a deterministic rule classifier by default. For semantic tagging install `pip install -e ".[semantic]"` and
add `--classifier zero-shot` (downloads a Hugging Face model on first use; tune with `--confidence-threshold`
and `--max-topics`). Predictions are model output, not verified horticultural advice.

Clean up an older knowledge export without re-crawling:
```bash
python -m plantscraper.upgrade path/to/gardening_knowledge.json -o knowledge_v3_output
```

## Tests
```bash
pip install -r requirements-dev.txt
python -m pytest
```
The suite runs against local mock sites (pagination, robots.txt, noise removal, three different page layouts,
page-type filtering, CLI end-to-end, JS rendering) and unit tests for names, topics and quality rules.

## Limitations
- It cannot bypass logins, paywalls, CAPTCHAs, anti-bot systems or robots.txt, and it should not.
- Infinite scroll, PDFs and content hidden behind interactions may need a dedicated adapter.
- Page types, plant names, Latin names and topics are heuristic suggestions, not botanical verification. Keep source
  URLs, review uncertain records and do not infer care requirements that are not stated.
- Results vary by site structure. Start with a small `--max-plants` and inspect the output (and the skipped-page
  reasons) before a large crawl.
- Respect each site's terms of service and copyright, and crawl slowly.

## Changes in 1.5
- **Heading-aware classification.** Section headings ("Where to grow", "How to prune", "Pests and diseases"...) now decide
  the topic of the sentences below them; keywords are used only inside generic sections, to choose between topics, and to
  back-fill empty topics. Strong keyword evidence can still override a heading.
- **Cleaner text.** `<br>` splits glued paragraphs; bold run-in headings are separated from their text; month-calendar
  widgets are removed; the sentence splitter no longer breaks on "No. 3", "e.g.", "var." etc.
- **Fewer wrong sentences.** Video blurbs ("In this clip..."), "in our Grow Guide" pointers and medicinal claims are not
  advice; "water" in "jet of water", "watercress" or "place in water" no longer counts as watering. Summaries skip teasers.
- **Latin names.** Cultivar mentions count less than the species itself; alternatives are in a new `latin_alternatives` column.
- **Sitemap fallback** (`--sitemap`) for listings that use JavaScript "load more"; sitemap URLs are pre-filtered by slug.
- **`--max-plants` counts kept pages**, with a fetch cap of 6x to bound runtime.
- **Quieter, smarter fetcher.** The missing-Playwright warning appears once; JavaScript detection looks at visible text only.
- **Site-neutral promo rule.** Topic words like "Christmas tree" no longer mark a page as promotional.
- Output: `headings` stored in the JSON (so old exports can be re-processed), `## headings` in the txt files.

## Changes in 1.4
- New `page_type` detection and `--page-types` filter (reviews, listicles, podcasts, promos and seasonal pages are skipped by default).
- Plant-relevance gate (`plant_signal`).
- New `latin_name` field; better common-name extraction.
- Teaser sentences and questions are no longer filed as care advice; fewer false topic hits (fruit "rot", "pick any…").
- `--max-pages` now means the same thing in both modes; the interactive URL prompt was replaced by a normal CLI error.
- User-Agent reports the real version; repository cleaned of caches and stale output.

## License
MIT
