#!/usr/bin/env python3
"""Read-only French subtitle table boundary and ID audit.

Reads only the French subtitle BIN and its extracted CSV. It does not decode
text, modify either source, repair offsets, or infer corrected boundaries.
"""
from __future__ import annotations

import csv
import json
import struct
from collections import defaultdict
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
BIN_PATH = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
CSV_PATH = ROOT / "extracted" / "LocalizationPackage_French_Subtitles.csv"
OUT_PATH = ROOT / "extracted" / "french_table_boundary_audit.json"
MARKER = bytes.fromhex("b5 89 83 d2")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def main() -> int:
    for path in (BIN_PATH, CSV_PATH):
        if not path.is_file():
            raise SystemExit(f"Required French-only input missing: {path}")

    blob = BIN_PATH.read_bytes()
    marker_pos = blob.find(MARKER)
    if marker_pos < 0 or blob.find(MARKER, marker_pos + 1) >= 0:
        raise SystemExit("French indexed-data marker missing or ambiguous")

    data = blob[marker_pos + 8:]
    require(len(data) >= 4, "Indexed data header truncated")

    max_index, fragment_count = struct.unpack_from(">HH", data, 0)
    descriptor_pos = 4 + fragment_count * 4
    require(descriptor_pos + 2 <= len(data), "Fragment table exceeds indexed data")

    table_count = struct.unpack_from(">H", data, descriptor_pos)[0]
    descriptor_start = descriptor_pos + 2
    descriptor_end = descriptor_start + table_count * 12
    require(table_count > 0, "No tables declared")
    require(descriptor_end <= len(data), "Table descriptors exceed indexed data")

    descriptors = [
        struct.unpack_from(">III", data, descriptor_start + i * 12)
        for i in range(table_count)
    ]

    csv_by_table = defaultdict(list)
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"table", "string_id", "text"}
        require(required.issubset(set(reader.fieldnames or [])),
                f"CSV columns mismatch: {reader.fieldnames}")
        for line_no, row in enumerate(reader, start=2):
            try:
                table_index = int(row["table"])
                string_id = int(row["string_id"])
            except (TypeError, ValueError):
                raise SystemExit(f"Invalid table or String ID at CSV line {line_no}")
            csv_by_table[table_index].append({
                "line": line_no,
                "string_id": string_id,
                "text_length_chars": len(row.get("text") or ""),
            })

    table_reports = []
    text_spans = []
    directory_spans = []

    for table_index, (first_id, text_off, entries_off) in enumerate(descriptors):
        item = {
            "table": table_index,
            "first_id": first_id,
            "text_offset": text_off,
            "entries_offset": entries_off,
        }

        if entries_off + 4 > len(data):
            item["status"] = "ERROR_DIRECTORY_HEADER_OUT_OF_BOUNDS"
            table_reports.append(item)
            continue

        raw_count, first_end = struct.unpack_from(">HH", data, entries_off)
        records_end = entries_off + 4 + raw_count * 4
        item["raw_count_field"] = raw_count
        item["raw_record_count"] = raw_count + 1
        item["records_end_offset"] = records_end
        item["directory_in_bounds"] = records_end <= len(data)

        if records_end > len(data):
            item["status"] = "ERROR_DIRECTORY_OUT_OF_BOUNDS"
            table_reports.append(item)
            continue

        ids = [first_id]
        ends = [first_end]
        q = entries_off + 4
        id_offsets = []
        for _ in range(raw_count):
            id_offset, end_offset = struct.unpack_from(">HH", data, q)
            q += 4
            id_offsets.append(id_offset)
            ids.append(first_id + id_offset)
            ends.append(end_offset)

        non_monotonic = [
            {"record_index": i, "previous_end": ends[i - 1], "end": ends[i]}
            for i in range(1, len(ends))
            if ends[i] < ends[i - 1]
        ]
        last_end = ends[-1]
        text_end = text_off + last_end
        text_in_bounds = text_off <= len(data) and text_end <= len(data)
        csv_rows = csv_by_table.get(table_index, [])
        csv_ids = [row["string_id"] for row in csv_rows]
        mismatches = [
            {"index": i, "raw_id": ids[i], "csv_id": csv_ids[i]}
            for i in range(min(len(ids), len(csv_ids)))
            if ids[i] != csv_ids[i]
        ]

        item.update({
            "id_offsets_first_12": id_offsets[:12],
            "ids_unique": len(ids) == len(set(ids)),
            "ids_strictly_increasing": all(ids[i] > ids[i - 1] for i in range(1, len(ids))),
            "end_offsets_monotonic": not non_monotonic,
            "non_monotonic_examples": non_monotonic[:8],
            "first_text_end": first_end,
            "last_text_end": last_end,
            "text_span_start": text_off,
            "text_span_end": text_end,
            "text_span_bytes": last_end,
            "text_span_in_bounds": text_in_bounds,
            "csv_rows": len(csv_rows),
            "raw_ids": len(ids),
            "csv_id_mismatches": len(mismatches) + abs(len(ids) - len(csv_ids)),
            "csv_id_mismatch_examples": mismatches[:12],
            "csv_ids_match_raw_order": len(ids) == len(csv_ids) and not mismatches,
            "status": "SCANNED",
        })
        text_spans.append((table_index, text_off, text_end))
        directory_spans.append((table_index, entries_off, records_end))
        table_reports.append(item)

    text_overlaps = []
    for i, left in enumerate(text_spans):
        for right in text_spans[i + 1:]:
            if max(left[1], right[1]) < min(left[2], right[2]):
                text_overlaps.append({
                    "table_a": left[0], "table_b": right[0],
                    "overlap_start": max(left[1], right[1]),
                    "overlap_end": min(left[2], right[2]),
                })

    report = {
        "report_type": "read_only_french_table_boundary_and_id_audit",
        "source_package": BIN_PATH.name,
        "source_csv": CSV_PATH.name,
        "indexed_data_bytes": len(data),
        "max_index_size": max_index,
        "fragment_count": fragment_count,
        "table_count": table_count,
        "descriptor_region": {
            "start": descriptor_start,
            "end": descriptor_end,
            "in_bounds": descriptor_end <= len(data),
        },
        "tables": table_reports,
        "text_span_overlaps": text_overlaps,
        "limitations": [
            "French subtitle package and French subtitle CSV only.",
            "ID offsets are interpreted as FirstID + IDOffset, matching the reference reader.",
            "This validates directory arithmetic, ID order, monotonic end offsets, and broad bounds only.",
            "It does not decode fragments or prove that extracted text is semantically or byte-for-byte correct.",
            "Text span overlap is a diagnostic flag, not an automatic corruption verdict.",
            "No input file is modified and no offsets are repaired.",
        ],
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Report: {OUT_PATH}")
    print(f"Indexed data bytes: {len(data)} | tables: {table_count}")
    for item in table_reports:
        print(
            f"Table {item['table']}: status={item['status']} | "
            f"raw={item.get('raw_record_count', 'n/a')} | "
            f"CSV={item.get('csv_rows', 'n/a')} | "
            f"IDs_match={item.get('csv_ids_match_raw_order', 'n/a')} | "
            f"ends_monotonic={item.get('end_offsets_monotonic', 'n/a')} | "
            f"text_bounds={item.get('text_span_in_bounds', 'n/a')}"
        )
    print(f"Text span overlaps: {len(text_overlaps)}")
    print("Read-only French table audit complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
