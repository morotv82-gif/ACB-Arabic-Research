#!/usr/bin/env python3
"""Read-only binary layout inventory for the French subtitle localization payload.

Declared text spans use the table's final EndOffset. Decoder read extents are
reported separately because a multi-byte token may cross that logical boundary.
Every other byte is an unclassified gap, never assumed to be disposable padding.
No source/package bytes are modified.
"""
from __future__ import annotations

import csv
import hashlib
import json
import struct
from pathlib import Path

from french_decode_validation import (
    BIN_PATH, CSV_PATH, MARKER, DecodeError, decode_fragments, decode_table
)

ROOT = Path.home() / "ACB_AR_WORK"
OUT_PATH = ROOT / "extracted" / "french_package_layout_inventory.json"


def add_region(regions: list[dict], name: str, start: int, end: int,
               kind: str, **extra) -> None:
    if start < 0 or end < start:
        raise SystemExit(f"Invalid region {name}: [{start}, {end})")
    regions.append({
        "name": name,
        "kind": kind,
        "start": start,
        "end_exclusive": end,
        "length": end - start,
        **extra,
    })


def main() -> int:
    for path in (BIN_PATH, CSV_PATH):
        if not path.is_file():
            raise SystemExit(f"Required French-only input missing: {path}")

    blob = BIN_PATH.read_bytes()
    marker_pos = blob.find(MARKER)
    if marker_pos < 0 or blob.find(MARKER, marker_pos + 1) >= 0:
        raise SystemExit("French indexed-data marker missing or ambiguous")
    indexed_start = marker_pos + 8
    data = blob[indexed_start:]
    if len(data) < 4:
        raise SystemExit("Indexed-data header truncated")

    max_index_size, fragment_count = struct.unpack_from(">HH", data, 0)
    fragment_end = 4 + fragment_count * 4
    if max_index_size == 0 or fragment_end > len(data):
        raise SystemExit("Invalid fragment table header or bounds")

    if fragment_end + 2 > len(data):
        raise SystemExit("Table count field outside indexed data")
    table_count = struct.unpack_from(">H", data, fragment_end)[0]
    descriptor_start = fragment_end + 2
    descriptor_end = descriptor_start + table_count * 12
    if table_count == 0 or descriptor_end > len(data):
        raise SystemExit("Invalid table descriptor array")

    descriptors = [
        struct.unpack_from(">III", data, descriptor_start + i * 12)
        for i in range(table_count)
    ]
    fragments = decode_fragments(data, fragment_count)
    index_mask = max_index_size * 255

    csv_rows: dict[tuple[int, int], str] = {}
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"table", "string_id", "text"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise SystemExit(f"CSV columns mismatch: {reader.fieldnames}")
        for line_no, row in enumerate(reader, start=2):
            key = (int(row["table"]), int(row["string_id"]))
            if key in csv_rows:
                raise SystemExit(f"Duplicate CSV key at line {line_no}: {key}")
            csv_rows[key] = row.get("text") or ""

    regions: list[dict] = []
    add_region(regions, "indexed_header_and_fragment_table", 0, fragment_end,
               "understood_structure", fragment_count=fragment_count,
               max_index_size=max_index_size)
    add_region(regions, "table_count_and_descriptors", fragment_end,
               descriptor_end, "understood_structure", table_count=table_count,
               descriptor_start=descriptor_start)

    table_reports = []
    decoded_keys = set()
    for table_index, (first_id, text_offset, entries_offset) in enumerate(descriptors):
        if entries_offset + 4 > len(data):
            raise SystemExit(f"Table {table_index}: entry header outside indexed data")
        additional_count, first_end = struct.unpack_from(">HH", data, entries_offset)
        directory_end = entries_offset + 4 + additional_count * 4
        if directory_end > len(data):
            raise SystemExit(f"Table {table_index}: entry directory outside indexed data")

        rows = decode_table(
            data, first_id, text_offset, entries_offset,
            max_index_size, index_mask, fragments
        )
        if len(rows) != additional_count + 1:
            raise SystemExit(f"Table {table_index}: decoded row count mismatch")

        mismatches = []
        for row in rows:
            key = (table_index, row["string_id"])
            decoded_keys.add(key)
            if csv_rows.get(key) != row["text"]:
                mismatches.append(row["string_id"])
        if mismatches:
            raise SystemExit(
                f"Table {table_index}: French CSV mismatch at IDs {mismatches[:10]}"
            )

        declared_text_bytes = rows[-1]["encoded_end"] if rows else 0
        consumed_text_bytes = rows[-1]["consumed_end"] if rows else 0
        text_end = text_offset + declared_text_bytes
        decoder_read_end = text_offset + consumed_text_bytes
        if (text_offset > len(data) or text_end > len(data)
                or decoder_read_end > len(data)):
            raise SystemExit(f"Table {table_index}: decoded text span outside indexed data")

        add_region(
            regions, f"table_{table_index}_entry_directory",
            entries_offset, directory_end, "understood_structure",
            rows=len(rows), first_string_id=first_id,
            last_string_id=rows[-1]["string_id"] if rows else None,
            additional_count=additional_count,
        )
        add_region(
            regions, f"table_{table_index}_encoded_text",
            text_offset, text_end, "understood_structure",
            rows=len(rows), decoded_text_matches_csv=True,
            last_end_offset=declared_text_bytes,
            declared_text_bytes=declared_text_bytes,
            decoder_consumed_bytes=consumed_text_bytes,
            decoder_read_end_exclusive=decoder_read_end,
            final_entry_boundary_overshoot=consumed_text_bytes - declared_text_bytes,
        )

        table_reports.append({
            "table": table_index,
            "first_string_id": first_id,
            "last_string_id": rows[-1]["string_id"] if rows else None,
            "rows": len(rows),
            "text_offset": text_offset,
            "entries_offset": entries_offset,
            "entry_directory_start": entries_offset,
            "entry_directory_end_exclusive": directory_end,
            "entry_directory_bytes": directory_end - entries_offset,
            "first_end_offset": first_end,
            "last_end_offset": rows[-1]["encoded_end"] if rows else 0,
            "declared_text_bytes": declared_text_bytes,
            "decoder_consumed_bytes": consumed_text_bytes,
            "text_end_exclusive": text_end,
            "decoder_read_end_exclusive": decoder_read_end,
            "final_entry_boundary_overshoot": consumed_text_bytes - declared_text_bytes,
            "decoded_text_matches_french_csv": True,
        })

    csv_only = set(csv_rows) - decoded_keys
    if csv_only:
        raise SystemExit(f"{len(csv_only)} French CSV keys were not decoded")

    # Sort all understood intervals and identify overlaps and unknown gaps.
    ordered = sorted(regions, key=lambda r: (r["start"], r["end_exclusive"]))
    overlaps = []
    gaps = []
    cursor = 0
    for region in ordered:
        start, end = region["start"], region["end_exclusive"]
        if start > cursor:
            gaps.append({
                "start": cursor,
                "end_exclusive": start,
                "length": start - cursor,
                "classification": "UNCLASSIFIED_NOT_ASSUMED_PADDING",
            })
        if start < cursor:
            overlaps.append({
                "region": region["name"],
                "overlap_start": start,
                "overlap_end_exclusive": min(cursor, end),
                "overlap_bytes": max(0, min(cursor, end) - start),
            })
        cursor = max(cursor, end)
    if cursor < len(data):
        gaps.append({
            "start": cursor,
            "end_exclusive": len(data),
            "length": len(data) - cursor,
            "classification": "UNCLASSIFIED_NOT_ASSUMED_PADDING",
        })

    report = {
        "status": "LAYOUT_INVENTORIED",
        "source_package": BIN_PATH.name,
        "source_package_bytes": len(blob),
        "source_package_sha256": hashlib.sha256(blob).hexdigest(),
        "source_csv": CSV_PATH.name,
        "source_csv_sha256": hashlib.sha256(CSV_PATH.read_bytes()).hexdigest(),
        "marker_offset_in_package": marker_pos,
        "indexed_data_offset_in_package": indexed_start,
        "indexed_data_bytes": len(data),
        "prefix_before_indexed_data_hex_first_64": blob[:min(indexed_start, 64)].hex(" "),
        "max_index_size": max_index_size,
        "fragment_count": fragment_count,
        "table_count": table_count,
        "decoded_french_rows": len(decoded_keys),
        "csv_rows": len(csv_rows),
        "all_decoded_text_matches_french_csv": len(decoded_keys) == len(csv_rows),
        "tables": table_reports,
        "understood_regions_sorted": ordered,
        "unclassified_gaps": gaps,
        "overlaps_between_understood_regions": overlaps,
        "limitations": [
            "French subtitle payload and French subtitle CSV only.",
            "Only structures understood by the current decoder are classified.",
            "Unclassified gaps are preserved as unknown; they are not assumed to be padding or safe to discard.",
            "Offsets are reported relative to the indexed-data start unless explicitly named as package offsets.",
            "This is an inventory, not a serializer or a proof of engine acceptance.",
            "No source package, CSV, table, or game file is modified.",
        ],
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("STATUS:", report["status"])
    print("Package bytes:", len(blob), "| indexed-data bytes:", len(data))
    print("French rows verified:", len(decoded_keys), "| CSV rows:", len(csv_rows))
    print("Fragment count:", fragment_count, "| table count:", table_count)
    for table in table_reports:
        print(
            f"Table {table['table']}: rows={table['rows']} | "
            f"entry_dir=[{table['entry_directory_start']},"
            f"{table['entry_directory_end_exclusive']}) "
            f"({table['entry_directory_bytes']} bytes) | "
            f"declared_text=[{table['text_offset']},{table['text_end_exclusive']}) "
            f"({table['declared_text_bytes']} bytes) | "
            f"decoder_read_end={table['decoder_read_end_exclusive']} "
            f"(consumed={table['decoder_consumed_bytes']}, "
            f"overshoot={table['final_entry_boundary_overshoot']})"
        )
    print("Unclassified gaps:", len(gaps),
          "| total bytes:", sum(g["length"] for g in gaps))
    print("Understood-region overlaps:", len(overlaps))
    print("Report:", OUT_PATH)
    print("Read-only French package layout inventory complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
