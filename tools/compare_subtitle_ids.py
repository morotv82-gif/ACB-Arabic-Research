#!/usr/bin/env python3
"""Compare extracted English/French subtitle CSVs by table and String ID.

Read-only: does not alter source packages or extracted CSVs.
"""
from pathlib import Path
import csv
import json
from collections import defaultdict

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
    en_map = {(r["table"], r["string_id"]): r["text"] for r in en_rows}
    fr_map = {(r["table"], r["string_id"]): r["text"] for r in fr_rows}
    en_keys, fr_keys = set(en_map), set(fr_map)
    common = sorted(en_keys & fr_keys)

    tables = []
    all_tables = sorted({k[0] for k in en_keys | fr_keys})
    for t in all_tables:
        ek = {k for k in en_keys if k[0] == t}
        fk = {k for k in fr_keys if k[0] == t}
        shared = sorted(ek & fk)
        tables.append({
            "table": t,
            "english_rows": len(ek),
            "french_rows": len(fk),
            "shared_ids": len(shared),
            "english_only_ids": len(ek - fk),
            "french_only_ids": len(fk - ek),
            "sample_shared": [
                {
                    "string_id": sid,
                    "english": en_map[(t, sid)][:180],
                    "french": fr_map[(t, sid)][:180],
                }
                for _, sid in shared[:8]
            ],
        })

    report = {
        "report_type": "read_only_subtitle_string_id_comparison",
        "english_rows": len(en_rows),
        "french_rows": len(fr_rows),
        "shared_ids_total": len(common),
        "english_only_ids_total": len(en_keys - fr_keys),
        "french_only_ids_total": len(fr_keys - en_keys),
        "duplicate_english_keys": len(en_rows) - len(en_map),
        "duplicate_french_keys": len(fr_rows) - len(fr_map),
        "tables": tables,
        "limitations": [
            "Matching IDs do not prove the decoded text boundaries are correct.",
            "This compares only rows emitted by the current extractor.",
            "No package or CSV files are modified.",
        ],
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Report: {OUT}")
    print(f"English rows: {len(en_rows)} | French rows: {len(fr_rows)}")
    print(f"Shared IDs: {len(common)} | English-only: {len(en_keys-en_keys.intersection(fr_keys))} | French-only: {len(fr_keys-en_keys)}")
    print(f"Duplicate keys: English={report['duplicate_english_keys']} French={report['duplicate_french_keys']}")
    for t in tables:
        print(
            f"Table {t['table']}: EN={t['english_rows']} FR={t['french_rows']} "
            f"shared={t['shared_ids']} EN-only={t['english_only_ids']} FR-only={t['french_only_ids']}"
        )


if __name__ == "__main__":
    main()
