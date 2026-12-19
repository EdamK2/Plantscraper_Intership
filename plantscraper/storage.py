"""Save records as CSV, JSON and plain text."""
import csv
import hashlib
import json
import re
from pathlib import Path

from .structure import CATEGORIES


def slug(url):
    base = re.sub(r"[^a-z0-9]+", "-", url.split("://")[-1].lower()).strip("-")
    return f"{base[:70]}-{hashlib.sha1(url.encode()).hexdigest()[:6]}" if len(base) > 70 else base


def save(records, out_dir, formats=("csv", "json", "txt"), stem="plant_data"):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    if "csv" in formats:
        # one row per plant, one column per care topic (readable in Excel / pandas)
        p = out / f"{stem}.csv"
        with p.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            flags = bool(records) and "kept" in records[0]  # 'all pages' dataset also records the filter verdict
            w.writerow(["name", "latin_name", "latin_alternatives", "page_type", "title", "url", "summary", *CATEGORIES, "scraped_at",
                        *(["kept", "skip_reason"] if flags else [])])
            for r in records:
                w.writerow([r["name"], r.get("latin_name", ""), "; ".join(r.get("latin_alternatives", [])), r.get("page_type", ""), r["title"], r["url"], r["summary"],
                            *[" | ".join(r["categories"][k]) for k in CATEGORIES], r["scraped_at"],
                            *([r["kept"], r["skip_reason"]] if flags else [])])
        written.append(p)
        # long format: one row per (plant, category, sentence) -> ideal for ML / LLM datasets
        p = out / f"{stem}_sentences.csv"
        with p.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["name", "latin_name", "category", "sentence", "url"])
            for r in records:
                for k in CATEGORIES:
                    for sent in r["categories"][k]:
                        w.writerow([r["name"], r.get("latin_name", ""), k, sent, r["url"]])
        written.append(p)
    if "json" in formats:
        p = out / f"{stem}.json"
        p.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
        written.append(p)
    if "txt" in formats:
        d = out / f"{stem}_txt"
        d.mkdir(exist_ok=True)
        for r in records:
            heads = {i for i, _ in r.get("headings", [])}
            body = "\n".join(("\n## " + ln) if i in heads else ln for i, ln in enumerate(r["lines"]))
            (d / f"{slug(r['url'])}.txt").write_text(f"{r['title']}\n{r['url']}\n\n{body}\n", encoding="utf-8")
        written.append(d)
    return written


def save_knowledge(documents, out_dir, stem="gardening_knowledge"):
    """Write provenance-preserving document JSON and fact-level CSV/JSONL."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / f"{stem}.json"
    json_path.write_text(json.dumps(documents, ensure_ascii=False, indent=2), encoding="utf-8")
    facts = [fact for doc in documents for fact in doc.get("facts", [])]
    csv_path = out / f"{stem}_facts.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["fact_id", "text", "normalized_text", "content_kind", "topics", "topic_scores",
                    "entities", "section_heading", "source_url", "source_title", "confidence",
                    "quality_flags", "duplicate_group_id", "extraction_method", "review_status"])
        for fact in facts:
            source = fact.get("source", {})
            w.writerow([
                fact.get("fact_id"), fact.get("text"), fact.get("normalized_text"),
                fact.get("content_kind"), "|".join(fact.get("topics", [])),
                json.dumps(fact.get("topic_scores", {}), ensure_ascii=False),
                json.dumps(fact.get("entities", {}), ensure_ascii=False),
                fact.get("section_heading"), source.get("url"), source.get("page_title"),
                fact.get("confidence"), "|".join(fact.get("quality_flags", [])),
                fact.get("duplicate_group_id"), fact.get("extraction_method"),
                fact.get("review_status")
            ])
    jsonl_path = out / f"{stem}_facts.jsonl"
    jsonl_path.write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in facts), encoding="utf-8")
    return [json_path, csv_path, jsonl_path]
