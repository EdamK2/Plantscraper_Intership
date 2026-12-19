"""Upgrade existing v2 knowledge JSON without fetching the websites again.

This can only clean/relabel the text already present in the v2 export. A fresh crawl
is still needed to recover article paragraphs omitted by the earlier extraction.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from .knowledge import (
    _BOILERPLATE, _classify_rules, _content_kind, _extract_entities, _norm,
)
from .storage import save_knowledge


def upgrade_documents(documents: list[dict]) -> tuple[list[dict], dict]:
    upgraded, removed_titles, removed_boilerplate, removed_duplicates = [], 0, 0, 0
    before = 0
    after = 0
    topic_counts = Counter()
    kind_counts = Counter()
    for old_doc in documents:
        doc = dict(old_doc)
        metadata = dict(doc.get("document") or {})
        title = (metadata.get("title") or "").strip()
        kept, seen = [], set()
        for old_fact in doc.get("facts", []):
            before += 1
            text = (old_fact.get("text") or "").strip()
            if not text:
                continue
            if text.casefold() == title.casefold():
                removed_titles += 1
                continue
            if _BOILERPLATE.search(text):
                removed_boilerplate += 1
                continue
            normalized = _norm(text)
            if not normalized or normalized in seen:
                removed_duplicates += 1
                continue
            # Keep short but potentially meaningful list items; flag them rather than
            # silently deleting them. Empty/noise passages were already excluded above.
            seen.add(normalized)
            topics, _ = _classify_rules(text)
            kind = _content_kind(text)
            fact = dict(old_fact)
            fact.update({
                "normalized_text": normalized,
                "content_kind": kind,
                "legacy_topics": old_fact.get("topics", []),
                "topics": topics,
                "topic_scores": {},
                "entities": _extract_entities(text),
                "extraction_method": "v3_rules_reclassified_existing_text",
                "confidence": None,
                "quality_flags": (
                    (["needs_topic_review"] if topics == ["general_gardening"] else [])
                    + (["short_passage_review"] if len(text.split()) < 7 else [])
                    + (["content_kind_uncertain"] if kind == "other" else [])
                ),
                "review_status": "unreviewed",
                "duplicate_group_id": hashlib.sha256(normalized.encode()).hexdigest()[:16],
            })
            kept.append(fact)
            after += 1
            topic_counts.update(topics)
            kind_counts.update([kind])
        doc["facts"] = kept
        doc["processing_version"] = "3.0"
        upgraded.append(doc)
    duplicate_groups = Counter(
        fact.get("duplicate_group_id")
        for doc in upgraded for fact in doc.get("facts", [])
        if fact.get("duplicate_group_id")
    )
    repeated_groups = {key: count for key, count in duplicate_groups.items() if count > 1}
    report = {
        "input_documents": len(documents),
        "output_documents": len(upgraded),
        "input_facts": before,
        "output_facts": after,
        "removed_title_facts": removed_titles,
        "removed_boilerplate_facts": removed_boilerplate,
        "removed_within_document_duplicates": removed_duplicates,
        "cross_document_duplicate_groups_preserved": len(repeated_groups),
        "facts_in_cross_document_duplicate_groups": sum(repeated_groups.values()),
        "topic_counts": dict(topic_counts.most_common()),
        "content_kind_counts": dict(kind_counts.most_common()),
        "note": "Reprocessed existing extracted text only; no new page content was fetched.",
    }
    return upgraded, report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Clean and reclassify an existing PlantScraper knowledge JSON export.")
    parser.add_argument("input_json", help="path to gardening_knowledge.json")
    parser.add_argument("-o", "--out", default="knowledge_v3_output")
    args = parser.parse_args(argv)
    docs = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    upgraded, report = upgrade_documents(docs)
    paths = save_knowledge(upgraded, args.out, stem="gardening_knowledge_v3")
    report_path = Path(args.out) / "quality_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for path in paths:
        print("saved", path)
    print("saved", report_path)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
