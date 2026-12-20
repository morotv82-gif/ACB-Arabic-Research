#!/usr/bin/env python3
"""Read-only quality audit for the French subtitle localization package.

This tool deliberately uses French subtitle data only. It does not read English
files, alter CSVs/packages, repair text, or infer missing strings.
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
CSV_PATH = ROOT / "extracted" / "LocalizationPackage_French_Subtitles.csv"
BIN_PATH = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
OUT_PATH = ROOT / "extracted" / "french_subtitle_quality_report.json"


def main() -> int:
    if not CSV_PATH.is_file():
        raise SystemExit(f"French subtitle CSV not found: {CSV_PATH}")
    if not BIN_PATH.is_file():
        raise SystemExit(f"French subtitle package not found: {BIN_PATH}")

    rows = []
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"table", "string_id", "text"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise SystemExit(
                "CSV schema mismatch. Expected columns: table, string_id, text; "
                f"found: {reader.fieldnames}"
            )
        for line_no, row in enumerate(reader, start=2):
            try:
                table = int(row["table"])
                string_id = int(row["string_id"])
            except (TypeError, ValueError):
                continue
            rows.append({
                "line": line_no,
                "table": table,
                "string_id": string_id,
                "text": row.get("text") or "",
            })

    by_id = Counter(row["string_id"] for row in rows)
    by_table = defaultdict(list)
    for row in rows:
        by_table[row["table"]].append(row)

    suspicious = []
    empty_count = 0
    replacement_count = 0
    control_count = 0
    whitespace_edges = 0
    long_count = 0
    for row in rows:
        value = row["text"]
        reasons = []
        if not value:
            empty_count += 1
            reasons.append("empty_text")
        if "\ufffd" in value:
            replacement_count += 1
            reasons.append("unicode_replacement_character")
        if any(ord(ch) < 32 and ch not in "\t\n\r" for ch in value):
            control_count += 1
            reasons.append("control_character")
        if value and value != value.strip():
            whitespace_edges += 1
            reasons.append("leading_or_trailing_whitespace")
        if len(value) > 1000:
            long_count += 1
            reasons.append("over_1000_characters")
        # These are review flags only; they are not proof of a bad boundary.
        if re.search(r"(?<=[.!?])(?=[A-ZÀ-ÖØ-Þ])", value):
            reasons.append("possible_sentence_join")
        if reasons:
            suspicious.append({
                "table": row["table"],
                "string_id": row["string_id"],
                "text_length": len(value),
                "reasons": reasons,
                "text_sample": value[:220],
            })

    table_summary = []
    for table in sorted(by_table):
        table_rows = by_table[table]
        ids = [r["string_id"] for r in table_rows]
        table_summary.append({
            "table": table,
            "rows": len(table_rows),
            "unique_ids": len(set(ids)),
            "min_string_id": min(ids) if ids else None,
            "max_string_id": max(ids) if ids else None,
            "duplicate_id_rows": sum(n - 1 for n in Counter(ids).values() if n > 1),
            "first_ids_in_file_order": ids[:12],
            "last_ids_in_file_order": ids[-12:],
        })

    report = {
        "report_type": "read_only_french_subtitle_quality_audit",
        "source_csv": CSV_PATH.name,
        "source_package": BIN_PATH.name,
        "package_bytes": BIN_PATH.stat().st_size,
        "total_rows": len(rows),
        "unique_string_ids": len(by_id),
        "duplicate_id_rows": sum(n - 1 for n in by_id.values() if n > 1),
        "tables": table_summary,
        "text_review_flags": {
            "empty_text_rows": empty_count,
            "replacement_character_rows": replacement_count,
            "control_character_rows": control_count,
            "leading_or_trailing_whitespace_rows": whitespace_edges,
            "over_1000_character_rows": long_count,
            "rows_with_any_review_flag": len(suspicious),
        },
        "review_samples": suspicious[:100],
        "limitations": [
            "This audit uses French subtitle CSV and French package only.",
            "Heuristic text flags are review hints, not proof of corruption.",
            "A unique ID or plausible text does not prove correct byte boundaries.",
            "No source package or CSV is modified.",
        ],
    }
    OUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Report: {OUT_PATH}")
    print(f"French rows: {len(rows)} | unique IDs: {len(by_id)}")
    print(f"Duplicate ID rows: {report['duplicate_id_rows']}")
    for item in table_summary:
        print(
            f"Table {item['table']}: rows={item['rows']} "
            f"unique_ids={item['unique_ids']} duplicates={item['duplicate_id_rows']} "
            f"ID_range={item['min_string_id']}..{item['max_string_id']}"
        )
    print("Review flags:")
    for key, value in report["text_review_flags"].items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
