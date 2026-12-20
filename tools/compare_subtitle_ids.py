#!/usr/bin/env python3
"""Compare English/French subtitle rows by global String ID, not table number.

Table numbers are package-local and may not align across languages.
Read-only: does not modify packages or CSV inputs.
"""
from pathlib import Path
import csv
import json
from collections import Counter, defaultdict

ROOT = Path.home() / "ACB_AR_WORK"
EXTRACTED = ROOT / "extracted"
EN = EXTRACTED / "LocalizationPackage_English_Subtitles.csv"
FR = EXTRACTED / "LocalizationPackage_French_Subtitles.csv"
OUT = EXTRACTED / "subtitle_id_comparison.json"


def load(path):
    rows = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            try:
                table = int(row["table"])
                sid = int(row["string_id"])
            except (KeyError, ValueError):
                continue
            rows.append({"table": table, "string_id": sid, "text": row.get("text", "")})
    return rows


def main():
    for p in (EN, FR):
        if not p.is_file():
            raise SystemExit(f"Required CSV missing: {p}")

    en_rows, fr_rows = load(EN), load(FR)
    en_counts = Counter(r["string_id"] for r in en_rows)
    fr_counts = Counter(r["string_id"] for r in fr_rows)
    en_unique = {r["string_id"]: r for r in en_rows if en_counts[r["string_id"]] == 1}
    fr_unique = {r["string_id"]: r for r in fr_rows if fr_counts[r["string_id"]] == 1}
    en_ids, fr_ids = set(en_counts), set(fr_counts)
    shared = sorted(en_ids & fr_ids)

    # Matrix shows which package-local table contains each globally shared ID.
    matrix = Counter(
        (en_unique[sid]["table"], fr_unique[sid]["table"])
        for sid in shared if sid in en_unique and sid in fr_unique
    )
    table_matrix = [
        {"english_table": et, "french_table": ft, "shared_ids": count}
        for (et, ft), count in sorted(matrix.items())
    ]

    samples = []
    for sid in shared[:40]:
        if sid not in en_unique or sid not in fr_unique:
            continue
        e, f = en_unique[sid], fr_unique[sid]
        samples.append({
            "string_id": sid,
            "english_table": e["table"],
            "french_table": f["table"],
            "english": e["text"][:180],
            "french": f["text"][:180],
        })

    report = {
        "report_type": "read_only_global_subtitle_string_id_comparison",
        "comparison_key": "global string_id; table index is reported but not used as a match key",
        "english_rows": len(en_rows),
        "french_rows": len(fr_rows),
        "english_unique_ids": len(en_ids),
        "french_unique_ids": len(fr_ids),
        "shared_ids_total": len(shared),
        "english_only_ids_total": len(en_ids - fr_ids),
        "french_only_ids_total": len(fr_ids - en_ids),
        "duplicate_english_id_rows": sum(n - 1 for n in en_counts.values() if n > 1),
        "duplicate_french_id_rows": sum(n - 1 for n in fr_counts.values() if n > 1),
        "shared_ids_table_matrix": table_matrix,
        "sample_shared_global_ids": samples,
        "limitations": [
            "Only IDs emitted by the current extractor are compared.",
            "A shared ID does not prove that either decoded text boundary is correct.",
            "Text samples may be fragments or concatenated segments.",
            "No package or CSV files are modified.",
        ],
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Report: {OUT}")
    print(f"English rows/unique IDs: {len(en_rows)}/{len(en_ids)}")
    print(f"French rows/unique IDs: {len(fr_rows)}/{len(fr_ids)}")
    print(f"Global shared IDs: {len(shared)}")
    print(f"English-only IDs: {len(en_ids - fr_ids)}")
    print(f"French-only IDs: {len(fr_ids - en_ids)}")
    print(f"Duplicate rows: English={report['duplicate_english_id_rows']} French={report['duplicate_french_id_rows']}")
    print("Shared IDs by English-table -> French-table:")
    for item in table_matrix:
        print(f"  EN {item['english_table']} -> FR {item['french_table']}: {item['shared_ids']}")


if __name__ == "__main__":
    main()
