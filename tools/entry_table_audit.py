#!/usr/bin/env python3
"""Read-only audit of localization table entry directories.

Does not decode strings, repair offsets, write package files, or infer a corrected
layout. It reports raw entry metadata and conservative boundary checks.
"""
from __future__ import annotations

import json
import struct
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE_DIR = ROOT / "source_corrected"
REPORT_DIR = ROOT / "extracted"
MARKER = bytes.fromhex("b5 89 83 d2")
FILES = (
    "LocalizationPackage_English.bin",
    "LocalizationPackage_English_Subtitles.bin",
)


def be16(buf: bytes, pos: int) -> int:
    return struct.unpack_from(">H", buf, pos)[0]


def be32(buf: bytes, pos: int) -> int:
    return struct.unpack_from(">I", buf, pos)[0]


def inspect(path: Path) -> dict:
    blob = path.read_bytes()
    marker = blob.find(MARKER)
    if marker < 0 or blob.find(MARKER, marker + 1) >= 0:
        return {"file": path.name, "status": "ERROR", "error": "Marker missing or ambiguous"}

    start = marker + 8
    data = blob[start:]
    if len(data) < 4:
        return {"file": path.name, "status": "ERROR", "error": "Indexed data truncated"}

    max_index, fragment_count = struct.unpack_from(">HH", data, 0)
    desc_pos = 4 + fragment_count * 4
    if desc_pos + 2 > len(data):
        return {"file": path.name, "status": "ERROR", "error": "Fragment table exceeds file"}

    table_count = be16(data, desc_pos)
    desc_start = desc_pos + 2
    desc_end = desc_start + table_count * 12
    if not table_count or desc_end > len(data):
        return {"file": path.name, "status": "ERROR", "error": "Invalid descriptor region"}

    descriptors = []
    for i in range(table_count):
        first_id, text_off, entries_off = struct.unpack_from(">III", data, desc_start + i * 12)
        descriptors.append((first_id, text_off, entries_off))

    tables = []
    for i, (first_id, text_off, entries_off) in enumerate(descriptors):
        item = {
            "table_index": i,
            "first_string_id": first_id,
            "text_offset": text_off,
            "entries_offset": entries_off,
            "text_offset_in_bounds": text_off < len(data),
            "entries_header_in_bounds": entries_off + 4 <= len(data),
        }
        if entries_off + 4 > len(data):
            item["status"] = "SKIPPED_HEADER_OUT_OF_BOUNDS"
            tables.append(item)
            continue

        count = be16(data, entries_off)
        records_end = entries_off + 4 + count * 4
        item["raw_count_field"] = count
        item["record_count_if_format_is_count_plus_one"] = count + 1
        item["records_end_offset"] = records_end
        item["records_within_indexed_data"] = records_end <= len(data)

        if records_end > len(data):
            item["status"] = "SKIPPED_RECORDS_OUT_OF_BOUNDS"
            tables.append(item)
            continue

        first_end = be16(data, entries_off + 2)
        ends = [first_end]
        deltas = []
        q = entries_off + 4
        for _ in range(count):
            delta, end = struct.unpack_from(">HH", data, q)
            q += 4
            deltas.append(delta)
            ends.append(end)

        non_monotonic = []
        previous = 0
        for j, end in enumerate(ends):
            if end < previous:
                non_monotonic.append({"record_index": j, "previous_end": previous, "end": end})
            previous = end

        next_entries = [
            other[2] for j, other in enumerate(descriptors)
            if j != i and other[2] > entries_off
        ]
        nearest_next_entries = min(next_entries) if next_entries else None
        item.update({
            "first_text_end": first_end,
            "last_text_end": ends[-1],
            "end_offsets_monotonic": not non_monotonic,
            "non_monotonic_examples": non_monotonic[:8],
            "id_delta_zero_count": sum(x == 0 for x in deltas),
            "id_delta_examples_first_12": deltas[:12],
            "nearest_later_entries_offset": nearest_next_entries,
            "directory_overlaps_next_entries": (
                nearest_next_entries is not None and records_end > nearest_next_entries
            ),
            "status": "DIRECTORY_SCANNED",
        })
        tables.append(item)

    return {
        "file": path.name,
        "indexed_data_size": len(data),
        "max_index_size": max_index,
        "fragment_count": fragment_count,
        "table_count": table_count,
        "tables": tables,
        "limitations": [
            "This checks entry-directory metadata only; it does not decode text.",
            "A structurally scanned directory is not proof of correct string boundaries.",
            "No offsets are repaired and no package bytes are modified.",
        ],
    }


def main() -> int:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    results = []
    for name in FILES:
        path = SOURCE_DIR / name
        if not path.is_file():
            results.append({"file": name, "status": "MISSING"})
            continue
        try:
            results.append(inspect(path))
        except (OSError, ValueError, struct.error) as exc:
            results.append({"file": name, "status": "ERROR", "error": str(exc)})

    report = {
        "tool": "entry_table_audit.py",
        "report_type": "read_only_entry_directory_audit",
        "packages": results,
    }
    output = REPORT_DIR / "entry_table_audit_report.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Report: {output}")
    for package in results:
        print(f"- {package['file']}: {package.get('status', 'SCANNED')}")
        for table in package.get("tables", []):
            print(
                f"  Table {table['table_index']}: "
                f"{table.get('status')} | "
                f"count={table.get('raw_count_field', 'n/a')} | "
                f"monotonic={table.get('end_offsets_monotonic', 'n/a')} | "
                f"text_in_bounds={table.get('text_offset_in_bounds')}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
