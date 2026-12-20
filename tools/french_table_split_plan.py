#!/usr/bin/env python3
"""Read-only greedy split planner for re-encoding French subtitle tables.

Uses only the French subtitle BIN and French subtitle CSV. It estimates how
each existing table could be partitioned into UInt16-safe sub-tables while
preserving row order and every original String ID. It does not serialize or
modify any package/source file.
"""
from __future__ import annotations

import csv
import json
import struct
from collections import defaultdict
from pathlib import Path

from french_decode_validation import (
    MARKER, BIN_PATH, CSV_PATH, DecodeError, decode_fragments, decode_table
)
from french_encoder_feasibility import encode_fragment

ROOT = Path.home() / "ACB_AR_WORK"
OUT_PATH = ROOT / "extracted" / "french_table_split_plan.json"
UINT16_MAX = 0xFFFF
MAX_ADDITIONAL_ENTRIES = UINT16_MAX


def main() -> int:
    for path in (BIN_PATH, CSV_PATH):
        if not path.is_file():
            raise SystemExit(f"Required French-only input missing: {path}")

    blob = BIN_PATH.read_bytes()
    marker_pos = blob.find(MARKER)
    if marker_pos < 0 or blob.find(MARKER, marker_pos + 1) >= 0:
        raise SystemExit("French indexed-data marker missing or ambiguous")
    data = blob[marker_pos + 8:]
    if len(data) < 4:
        raise SystemExit("Indexed-data header truncated")

    max_index_size, fragment_count = struct.unpack_from(">HH", data, 0)
    if max_index_size == 0:
        raise SystemExit("Invalid zero maximum index size")
    index_mask = max_index_size * 255

    descriptor_pos = 4 + fragment_count * 4
    if descriptor_pos + 2 > len(data):
        raise SystemExit("Fragment table exceeds indexed data")
    table_count = struct.unpack_from(">H", data, descriptor_pos)[0]
    descriptor_start = descriptor_pos + 2
    descriptor_end = descriptor_start + table_count * 12
    if not table_count or descriptor_end > len(data):
        raise SystemExit("Invalid or truncated table descriptor region")
    descriptors = [
        struct.unpack_from(">III", data, descriptor_start + i * 12)
        for i in range(table_count)
    ]

    csv_rows: dict[tuple[int, int], str] = {}
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not {"table", "string_id", "text"}.issubset(reader.fieldnames or []):
            raise SystemExit(f"CSV columns mismatch: {reader.fieldnames}")
        for line_no, row in enumerate(reader, start=2):
            key = (int(row["table"]), int(row["string_id"]))
            if key in csv_rows:
                raise SystemExit(f"Duplicate CSV key at line {line_no}: {key}")
            csv_rows[key] = row.get("text") or ""

    fragments = decode_fragments(data, fragment_count)
    char_to_indices: dict[str, list[int]] = defaultdict(list)
    for index, fragment in enumerate(fragments):
        if index > 0 and len(fragment) == 1:
            char_to_indices[fragment].append(index)

    chosen: dict[str, int] = {}
    for character, indexes in char_to_indices.items():
        valid = []
        for index in indexes:
            try:
                encoded = encode_fragment(index, max_index_size, index_mask)
                valid.append((len(encoded), index))
            except ValueError:
                continue
        if valid:
            chosen[character] = min(valid)[1]

    table_reports = []
    all_keys = set()
    total_parts = 0
    all_constraints_pass = True

    for table_index, (first_id, text_offset, entries_offset) in enumerate(descriptors):
        rows = decode_table(
            data, first_id, text_offset, entries_offset,
            max_index_size, index_mask, fragments
        )
        weighted_rows = []
        for row in rows:
            key = (table_index, row["string_id"])
            all_keys.add(key)
            source_text = csv_rows.get(key)
            if source_text is None or source_text != row["text"]:
                raise SystemExit(
                    f"French decoder/CSV mismatch at table {table_index}, "
                    f"String ID {row['string_id']}"
                )
            missing_chars = sorted(set(row["text"]) - set(chosen))
            if missing_chars:
                raise SystemExit(
                    f"Unencodable character in table {table_index}, "
                    f"String ID {row['string_id']}: "
                    + ", ".join(f"U+{ord(c):04X}" for c in missing_chars)
                )
            encoded_length = sum(
                len(encode_fragment(chosen[ch], max_index_size, index_mask))
                for ch in row["text"]
            )
            if encoded_length > UINT16_MAX:
                raise SystemExit(
                    f"Single string exceeds UInt16 at table {table_index}, "
                    f"String ID {row['string_id']}: {encoded_length} bytes"
                )
            weighted_rows.append({
                "string_id": row["string_id"],
                "encoded_bytes": encoded_length,
            })

        parts = []
        current = []
        current_bytes = 0
        for item in weighted_rows:
            prospective_count = len(current) + 1
            prospective_bytes = current_bytes + item["encoded_bytes"]
            prospective_id_delta = (
                item["string_id"] - current[0]["string_id"] if current else 0
            )
            must_split = bool(current) and (
                prospective_bytes > UINT16_MAX
                or prospective_id_delta > UINT16_MAX
                or (prospective_count - 1) > MAX_ADDITIONAL_ENTRIES
            )
            if must_split:
                parts.append(current)
                current = []
                current_bytes = 0

            current.append(item)
            current_bytes += item["encoded_bytes"]

        if current:
            parts.append(current)

        part_reports = []
        for part_index, part in enumerate(parts):
            byte_count = sum(item["encoded_bytes"] for item in part)
            id_delta = part[-1]["string_id"] - part[0]["string_id"]
            valid = (
                byte_count <= UINT16_MAX
                and id_delta <= UINT16_MAX
                and len(part) - 1 <= MAX_ADDITIONAL_ENTRIES
                and all(item["encoded_bytes"] <= UINT16_MAX for item in part)
            )
            all_constraints_pass = all_constraints_pass and valid
            part_reports.append({
                "part": part_index,
                "rows": len(part),
                "first_string_id": part[0]["string_id"],
                "last_string_id": part[-1]["string_id"],
                "maximum_id_delta_from_first": id_delta,
                "encoded_text_bytes": byte_count,
                "maximum_entry_bytes": max(item["encoded_bytes"] for item in part),
                "end_offset_fits_uint16": byte_count <= UINT16_MAX,
                "id_delta_fits_uint16": id_delta <= UINT16_MAX,
                "entry_count_fits_uint16": len(part) - 1 <= MAX_ADDITIONAL_ENTRIES,
                "constraints_pass": valid,
            })

        total_parts += len(parts)
        table_reports.append({
            "original_table": table_index,
            "original_rows": len(rows),
            "original_encoded_bytes": sum(x["encoded_bytes"] for x in weighted_rows),
            "planned_subtable_count": len(parts),
            "parts": part_reports,
        })

    csv_only = set(csv_rows) - all_keys
    if csv_only:
        raise SystemExit(f"CSV contains {len(csv_only)} keys absent from decoded tables")

    report = {
        "status": "SPLIT_PLAN_VALID" if all_constraints_pass else "SPLIT_PLAN_INVALID",
        "source_package": BIN_PATH.name,
        "source_csv": CSV_PATH.name,
        "decoded_and_csv_verified_rows": len(all_keys),
        "csv_rows": len(csv_rows),
        "original_table_count": table_count,
        "planned_subtable_count": total_parts,
        "preserves_original_row_order": True,
        "preserves_original_string_ids": True,
        "all_subtables_fit_uint16_constraints": all_constraints_pass,
        "tables": table_reports,
        "limitations": [
            "French subtitle package and French subtitle CSV only.",
            "This is a greedy layout estimate, not a serializer.",
            "It plans new sub-table boundaries but does not write descriptors, directories, or text bytes.",
            "It does not preserve original byte layout or unknown package regions.",
            "It does not establish Brotherhood engine acceptance or in-game rendering.",
            "No source or package file is modified.",
        ],
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", report["status"])
    print("Verified rows:", len(all_keys), "| CSV rows:", len(csv_rows))
    print("Original tables:", table_count, "| planned subtables:", total_parts)
    for table in table_reports:
        print(
            f"Table {table['original_table']}: rows={table['original_rows']} | "
            f"parts={table['planned_subtable_count']}"
        )
        for part in table["parts"]:
            print(
                f"  Part {part['part']}: rows={part['rows']} | "
                f"IDs={part['first_string_id']}..{part['last_string_id']} | "
                f"bytes={part['encoded_text_bytes']} | "
                f"ID_delta={part['maximum_id_delta_from_first']} | "
                f"valid={part['constraints_pass']}"
            )
    print("All UInt16 constraints pass:", all_constraints_pass)
    print("Report:", OUT_PATH)
    print("Read-only French table split planning complete.")
    return 0 if all_constraints_pass else 2


if __name__ == "__main__":
    raise SystemExit(main())
