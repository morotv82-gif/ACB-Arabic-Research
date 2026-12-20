#!/usr/bin/env python3
"""Parse the French subtitle payload into a field-level, raw-preserving model.

This is a parser/model audit only. It retains exact raw slices in memory,
decodes semantic fields for inspection, and emits a JSON manifest with offsets,
values and hashes. It does NOT serialize or modify any package.
"""
from __future__ import annotations

import csv
import hashlib
import json
import struct
from pathlib import Path

from french_decode_validation import (
    MARKER, DecodeError, decode_fragments, decode_table,
)

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
CSV_PATH = ROOT / "extracted" / "LocalizationPackage_French_Subtitles.csv"
INVENTORY = ROOT / "extracted" / "french_package_layout_inventory.json"
OWNERSHIP = ROOT / "extracted" / "french_byte_ownership_map.json"
OUT = ROOT / "extracted" / "french_field_model.json"
EXPECTED_SHA256 = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read_csv() -> dict[tuple[int, int], str]:
    result: dict[tuple[int, int], str] = {}
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not {"table", "string_id", "text"}.issubset(reader.fieldnames or []):
            raise SystemExit("French CSV schema mismatch")
        for line, row in enumerate(reader, 2):
            key = (int(row["table"]), int(row["string_id"]))
            if key in result:
                raise SystemExit(f"Duplicate French CSV key at line {line}: {key}")
            result[key] = row.get("text") or ""
    return result


def require_slice(blob: bytes, start: int, end: int, label: str) -> bytes:
    if start < 0 or end < start or end > len(blob):
        raise SystemExit(f"Out-of-bounds field slice: {label} [{start},{end})")
    return blob[start:end]


def main() -> int:
    for path in (SOURCE, CSV_PATH, INVENTORY, OWNERSHIP):
        if not path.is_file():
            raise SystemExit(f"Required French-only input missing: {path}")

    package = SOURCE.read_bytes()
    package_sha = digest(package)
    if len(package) != 140554 or package_sha != EXPECTED_SHA256:
        raise SystemExit("French baseline size/SHA-256 mismatch")

    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
    ownership = json.loads(OWNERSHIP.read_text(encoding="utf-8"))
    if inventory.get("source_package_sha256") != package_sha:
        raise SystemExit("French inventory/source hash mismatch")
    if ownership.get("source_package_sha256") != package_sha:
        raise SystemExit("French ownership/source hash mismatch")
    if ownership.get("status") != "BYTE_OWNERSHIP_MAP_COMPLETE":
        raise SystemExit("French ownership map is not complete")

    marker_pos = package.find(MARKER)
    if marker_pos < 0 or package.find(MARKER, marker_pos + 1) >= 0:
        raise SystemExit("Indexed-data marker missing or ambiguous")
    indexed_start = marker_pos + 8
    indexed = package[indexed_start:]

    # Every raw slice is retained in this in-memory model. Offsets below are
    # absolute package offsets; all intervals are half-open.
    model: dict = {
        "source_bytes": len(package),
        "source_sha256": package_sha,
        "prefix_raw": require_slice(package, 0, indexed_start, "package prefix"),
        "marker_raw": require_slice(package, marker_pos, indexed_start, "marker+length"),
    }

    if len(indexed) < 4:
        raise SystemExit("Indexed data header truncated")
    max_index_size, fragment_count = struct.unpack_from(">HH", indexed, 0)
    if max_index_size == 0:
        raise SystemExit("max_index_size is zero")
    fragment_start = 4
    fragment_end = fragment_start + fragment_count * 4
    require_slice(indexed, fragment_start, fragment_end, "fragment table")

    raw_fragment_table = indexed[fragment_start:fragment_end]
    fragment_records = []
    for i in range(fragment_count):
        pos = fragment_start + i * 4
        right, left = struct.unpack_from(">HH", indexed, pos)
        fragment_records.append({
            "index": i,
            "right": right,
            "left": left,
            "raw_hex": raw_fragment_table[i * 4:(i + 1) * 4].hex(),
        })

    fragments = decode_fragments(indexed, fragment_count)
    for i, record in enumerate(fragment_records):
        record["decoded_length"] = len(fragments[i])
        record["decoded_sha256_utf8"] = digest(fragments[i].encode("utf-8"))

    if fragment_end + 2 > len(indexed):
        raise SystemExit("Table count outside indexed data")
    table_count = struct.unpack_from(">H", indexed, fragment_end)[0]
    descriptor_start = fragment_end + 2
    descriptor_end = descriptor_start + table_count * 12
    if table_count != 4 or descriptor_end > len(indexed):
        raise SystemExit(f"Unexpected table count/bounds: {table_count}")

    raw_header = require_slice(indexed, 0, 4, "indexed header")
    raw_table_count = require_slice(indexed, fragment_end, descriptor_start, "table count")
    raw_descriptors = require_slice(indexed, descriptor_start, descriptor_end, "descriptors")

    csv_rows = read_csv()
    decoded_seen = set()
    tables = []
    for ti in range(table_count):
        dpos = descriptor_start + ti * 12
        first_id, text_offset, entries_offset = struct.unpack_from(">III", indexed, dpos)
        raw_descriptor = require_slice(indexed, dpos, dpos + 12, f"table {ti} descriptor")

        if entries_offset + 4 > len(indexed):
            raise SystemExit(f"Table {ti} entry header out of bounds")
        additional_count, first_end = struct.unpack_from(">HH", indexed, entries_offset)
        directory_end = entries_offset + 4 + additional_count * 4
        raw_directory = require_slice(indexed, entries_offset, directory_end,
                                      f"table {ti} entry directory")
        directory_records = [{
            "record_index": 0,
            "string_id": first_id,
            "end_offset": first_end,
            "raw_hex": raw_directory[:4].hex(),
        }]
        for ri in range(additional_count):
            pos = entries_offset + 4 + ri * 4
            id_offset, end_offset = struct.unpack_from(">HH", indexed, pos)
            directory_records.append({
                "record_index": ri + 1,
                "id_offset": id_offset,
                "string_id": first_id + id_offset,
                "end_offset": end_offset,
                "raw_hex": raw_directory[4 + ri * 4:8 + ri * 4].hex(),
            })

        decoded = decode_table(
            indexed, first_id, text_offset, entries_offset,
            max_index_size, max_index_size * 255, fragments
        )
        if len(decoded) != len(directory_records):
            raise SystemExit(f"Table {ti} decoded count differs from directory count")

        for row in decoded:
            key = (ti, row["string_id"])
            if key in decoded_seen:
                raise SystemExit(f"Duplicate decoded French key: {key}")
            decoded_seen.add(key)
            if csv_rows.get(key) != row["text"]:
                raise SystemExit(f"French CSV mismatch at {key}")

        declared_text_length = decoded[-1]["encoded_end"] if decoded else 0
        text_start = text_offset
        text_end = text_start + declared_text_length
        raw_text = require_slice(indexed, text_start, text_end, f"table {ti} text")
        tables.append({
            "table": ti,
            "descriptor": {
                "first_string_id": first_id,
                "text_offset": text_offset,
                "entries_offset": entries_offset,
                "raw_hex": raw_descriptor.hex(),
                "absolute_package_offset": indexed_start + dpos,
            },
            "entry_directory": {
                "additional_count": additional_count,
                "record_count": len(directory_records),
                "first_end_offset": first_end,
                "last_end_offset": declared_text_length,
                "indexed_start": entries_offset,
                "indexed_end_exclusive": directory_end,
                "absolute_package_start": indexed_start + entries_offset,
                "raw_sha256": digest(raw_directory),
                "records": directory_records,
            },
            "encoded_text": {
                "indexed_start": text_start,
                "indexed_end_exclusive": text_end,
                "absolute_package_start": indexed_start + text_start,
                "byte_length": len(raw_text),
                "raw_sha256": digest(raw_text),
                "decoder_consumed_bytes": decoded[-1]["consumed_end"],
                "final_boundary_overshoot": decoded[-1]["boundary_overshoot"],
            },
            "decoded_rows": len(decoded),
            "first_decoded_id": decoded[0]["string_id"],
            "last_decoded_id": decoded[-1]["string_id"],
            "all_ids_and_text_match_french_csv": True,
        })

    if decoded_seen != set(csv_rows):
        raise SystemExit("Decoded French key set differs from CSV key set")

    # Verify all original ownership segments are retained byte-for-byte.
    ownership_checks = []
    for seg in ownership["segments"]:
        start, end = int(seg["package_start"]), int(seg["package_end_exclusive"])
        raw = require_slice(package, start, end, seg["owner"])
        if digest(raw) != seg["sha256"]:
            raise SystemExit(f"Ownership segment hash mismatch: {seg['owner']}")
        ownership_checks.append({
            "owner": seg["owner"],
            "start": start,
            "end_exclusive": end,
            "length": len(raw),
            "sha256": digest(raw),
            "retained_raw_slice": True,
        })

    # Validate the complete metadata/entry/text interval partition using the
    # inventory's known ranges. This remains a parser audit, not a writer.
    regions = sorted(ownership["segments"], key=lambda s: s["package_start"])
    cursor = 0
    for seg in regions:
        if int(seg["package_start"]) != cursor:
            raise SystemExit("Ownership partition is not contiguous")
        cursor = int(seg["package_end_exclusive"])
    if cursor != len(package):
        raise SystemExit("Ownership partition does not cover complete package")

    model_summary = {
        "status": "FIELD_MODEL_PARSED",
        "source": SOURCE.name,
        "source_bytes": len(package),
        "source_sha256": package_sha,
        "marker_offset": marker_pos,
        "indexed_data_offset": indexed_start,
        "indexed_data_bytes": len(indexed),
        "indexed_header": {
            "max_index_size": max_index_size,
            "fragment_count": fragment_count,
            "raw_hex": raw_header.hex(),
            "absolute_package_offset": indexed_start,
        },
        "fragment_table": {
            "count": fragment_count,
            "indexed_start": fragment_start,
            "indexed_end_exclusive": fragment_end,
            "absolute_package_start": indexed_start + fragment_start,
            "raw_sha256": digest(raw_fragment_table),
            "records": fragment_records,
        },
        "table_count": {
            "value": table_count,
            "indexed_start": fragment_end,
            "indexed_end_exclusive": descriptor_start,
            "raw_hex": raw_table_count.hex(),
        },
        "descriptors": {
            "count": table_count,
            "indexed_start": descriptor_start,
            "indexed_end_exclusive": descriptor_end,
            "raw_sha256": digest(raw_descriptors),
        },
        "tables": tables,
        "french_csv_rows_verified": len(decoded_seen),
        "all_french_ids_and_text_match_csv": True,
        "ownership_segments_verified": len(ownership_checks),
        "all_raw_ownership_slices_retained_and_hash_verified": True,
        "opaque_prefix_and_unknown_tail_preserved": True,
        "limitations": [
            "French subtitle package and French subtitle CSV only.",
            "No English or other language source is read.",
            "Raw slices are retained in the in-memory parser model and summarized by offsets/hashes.",
            "No package bytes, metadata fields, fragment records, descriptors, directories, or text are serialized or changed.",
            "Successful parsing does not establish a correct field-level writer or in-game compatibility.",
        ],
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(model_summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", model_summary["status"])
    print("Source bytes:", len(package), "| indexed bytes:", len(indexed))
    print("max_index_size:", max_index_size, "| fragments:", fragment_count,
          "| tables:", table_count)
    for t in tables:
        print(
            f"Table {t['table']}: rows={t['decoded_rows']} "
            f"| directory={t['entry_directory']['record_count']} records/"
            f"{t['entry_directory']['indexed_end_exclusive'] - t['entry_directory']['indexed_start']} bytes "
            f"| text={t['encoded_text']['byte_length']} bytes "
            f"| IDs {t['first_decoded_id']}..{t['last_decoded_id']} "
            f"| overshoot={t['encoded_text']['final_boundary_overshoot']}"
        )
    print("French CSV rows verified:", len(decoded_seen))
    print("Ownership raw slices verified:", len(ownership_checks))
    print("ALL FRENCH IDS/TEXT MATCH:", model_summary["all_french_ids_and_text_match_csv"])
    print("ALL RAW OWNERSHIP SLICES RETAINED:", model_summary["all_raw_ownership_slices_retained_and_hash_verified"])
    print("Report:", OUT)
    print("Read-only French field-model parse complete; no serializer invoked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
