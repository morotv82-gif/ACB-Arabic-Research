#!/usr/bin/env python3
"""French-only segment-preserving no-op reassembly prototype.

This is deliberately NOT a field-regenerating serializer. It models ownership
segments, validates the complete partition, reassembles each original raw
segment in order, then reparses the output and checks all French IDs/text.
The source BIN and CSV are never modified.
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
CSV = ROOT / "extracted" / "LocalizationPackage_French_Subtitles.csv"
INVENTORY = ROOT / "extracted" / "french_package_layout_inventory.json"
OWNERSHIP = ROOT / "extracted" / "french_byte_ownership_map.json"
OUT_DIR = ROOT / "roundtrip_tests"
OUTPUT = OUT_DIR / "french_segment_reassembly.bin"
REPORT = OUT_DIR / "french_segment_reassembly.json"
EXPECTED_SOURCE_SHA256 = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_csv_rows() -> dict[tuple[int, int], str]:
    rows: dict[tuple[int, int], str] = {}
    with CSV.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"table", "string_id", "text"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise SystemExit(f"French CSV columns missing: {reader.fieldnames}")
        for line_no, row in enumerate(reader, start=2):
            key = (int(row["table"]), int(row["string_id"]))
            if key in rows:
                raise SystemExit(f"Duplicate French CSV key at line {line_no}: {key}")
            rows[key] = row.get("text") or ""
    return rows


def parse_and_compare(blob: bytes, csv_rows: dict[tuple[int, int], str]) -> dict:
    marker_pos = blob.find(MARKER)
    if marker_pos < 0 or blob.find(MARKER, marker_pos + 1) >= 0:
        raise DecodeError("Output indexed-data marker missing or ambiguous")
    data = blob[marker_pos + 8:]
    if len(data) < 4:
        raise DecodeError("Output indexed-data header truncated")

    max_index_size, fragment_count = struct.unpack_from(">HH", data, 0)
    fragment_end = 4 + fragment_count * 4
    if fragment_end + 2 > len(data):
        raise DecodeError("Output fragment table exceeds bounds")
    table_count = struct.unpack_from(">H", data, fragment_end)[0]
    descriptor_start = fragment_end + 2
    descriptor_end = descriptor_start + table_count * 12
    if not table_count or descriptor_end > len(data):
        raise DecodeError("Output table descriptors exceed bounds")

    descriptors = [
        struct.unpack_from(">III", data, descriptor_start + i * 12)
        for i in range(table_count)
    ]
    fragments = decode_fragments(data, fragment_count)
    index_mask = max_index_size * 255

    seen = set()
    decoded_rows = 0
    table_results = []
    for table_index, (first_id, text_offset, entries_offset) in enumerate(descriptors):
        rows = decode_table(
            data, first_id, text_offset, entries_offset,
            max_index_size, index_mask, fragments
        )
        matches = 0
        for row in rows:
            key = (table_index, row["string_id"])
            if key in seen:
                raise DecodeError(f"Duplicate decoded French key: {key}")
            seen.add(key)
            if key not in csv_rows or csv_rows[key] != row["text"]:
                raise DecodeError(
                    f"French output mismatch at table={table_index}, "
                    f"String ID={row['string_id']}"
                )
            matches += 1
        decoded_rows += len(rows)
        table_results.append({
            "table": table_index,
            "rows": len(rows),
            "first_string_id": rows[0]["string_id"] if rows else None,
            "last_string_id": rows[-1]["string_id"] if rows else None,
            "csv_text_matches": matches == len(rows),
        })

    csv_only = set(csv_rows) - seen
    if csv_only:
        raise DecodeError(f"Output missing {len(csv_only)} French CSV keys")
    return {
        "fragment_count": fragment_count,
        "table_count": table_count,
        "decoded_rows": decoded_rows,
        "csv_rows": len(csv_rows),
        "all_french_ids_and_text_match_csv": decoded_rows == len(csv_rows) and not csv_only,
        "tables": table_results,
    }


def main() -> int:
    for path in (SOURCE, CSV, INVENTORY, OWNERSHIP):
        if not path.is_file():
            raise SystemExit(f"Required French-only input/report missing: {path}")

    source = SOURCE.read_bytes()
    source_hash = sha256(source)
    if len(source) != 140554 or source_hash != EXPECTED_SOURCE_SHA256:
        raise SystemExit("Immutable French baseline size/SHA-256 mismatch")

    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))
    ownership = json.loads(OWNERSHIP.read_text(encoding="utf-8"))
    if inventory.get("status") != "LAYOUT_INVENTORIED":
        raise SystemExit("French layout inventory is not current/valid")
    if inventory.get("source_package_sha256") != source_hash:
        raise SystemExit("Inventory does not match immutable French source")
    if not inventory.get("all_decoded_text_matches_french_csv"):
        raise SystemExit("Inventory has not verified all French strings")
    if ownership.get("status") != "BYTE_OWNERSHIP_MAP_COMPLETE":
        raise SystemExit("French byte ownership map is not complete")
    if ownership.get("source_package_sha256") != source_hash:
        raise SystemExit("Ownership map does not match immutable French source")
    if not ownership.get("all_package_bytes_assigned_exactly_once"):
        raise SystemExit("Ownership map does not cover each package byte exactly once")

    segments = sorted(
        ownership["segments"],
        key=lambda item: (item["package_start"], item["package_end_exclusive"])
    )
    cursor = 0
    pieces = []
    segment_checks = []
    for segment in segments:
        start = int(segment["package_start"])
        end = int(segment["package_end_exclusive"])
        if start != cursor or end < start or end > len(source):
            raise SystemExit(
                f"Ownership partition invalid at {segment.get('owner')}: "
                f"expected {cursor}, got [{start},{end})"
            )
        raw = source[start:end]
        if len(raw) != int(segment["length"]):
            raise SystemExit(f"Segment length mismatch: {segment.get('owner')}")
        if sha256(raw) != segment["sha256"]:
            raise SystemExit(f"Segment SHA-256 mismatch: {segment.get('owner')}")
        pieces.append(raw)
        segment_checks.append({
            "owner": segment["owner"],
            "start": start,
            "end_exclusive": end,
            "length": len(raw),
            "sha256_verified": True,
        })
        cursor = end

    if cursor != len(source):
        raise SystemExit(f"Ownership partition ends at {cursor}, source ends at {len(source)}")

    rebuilt = b"".join(pieces)
    if len(rebuilt) != len(source):
        raise SystemExit("Reassembled output length mismatch")
    output_hash = sha256(rebuilt)
    if rebuilt != source or output_hash != source_hash:
        raise SystemExit("Segment-preserving reassembly is not byte-identical")

    csv_rows = load_csv_rows()
    parsed = parse_and_compare(rebuilt, csv_rows)

    # Explicitly verify opaque regions independently of the global byte match.
    opaque_checks = []
    for segment in ownership["unknown_segments"]:
        start = int(segment["package_start"])
        end = int(segment["package_end_exclusive"])
        opaque_checks.append({
            "owner": segment["owner"],
            "start": start,
            "end_exclusive": end,
            "byte_identical": rebuilt[start:end] == source[start:end],
            "length": end - start,
        })
    if not all(item["byte_identical"] for item in opaque_checks):
        raise SystemExit("An unknown-preserve range changed")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(rebuilt)
    report = {
        "status": "SEGMENT_REASSEMBLY_VERIFIED",
        "source": str(SOURCE),
        "output": str(OUTPUT),
        "source_bytes": len(source),
        "output_bytes": len(rebuilt),
        "source_sha256": source_hash,
        "output_sha256": output_hash,
        "byte_identical_to_source": rebuilt == source,
        "ownership_segments_verified": len(segment_checks),
        "all_segments_contiguous_and_hash_verified": True,
        "opaque_ranges": opaque_checks,
        "parse_after_reassembly": parsed,
        "limitations": [
            "This is a raw-segment-preserving reassembly prototype, not a field-regenerating serializer.",
            "No metadata, fragment table, descriptor, entry directory, or text bytes are regenerated.",
            "It proves the ownership map can reassemble the unchanged French payload and that the output reparses.",
            "No Arabic or other language source is read.",
            "No source BIN, CSV, Forge resource, APK, OBB, or installed game file is modified.",
        ],
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("STATUS:", report["status"])
    print("Source bytes:", len(source), "| output bytes:", len(rebuilt))
    print("Source SHA-256:", source_hash)
    print("Output SHA-256:", output_hash)
    print("BYTE_IDENTICAL_TO_SOURCE:", rebuilt == source)
    print("Ownership segments verified:", len(segment_checks))
    print("Opaque ranges byte-identical:", all(x["byte_identical"] for x in opaque_checks))
    print("Parsed fragments:", parsed["fragment_count"], "| tables:", parsed["table_count"])
    print("French rows:", parsed["decoded_rows"], "| CSV rows:", parsed["csv_rows"])
    print("ALL FRENCH IDS/TEXT MATCH:", parsed["all_french_ids_and_text_match_csv"])
    print("Output:", OUTPUT)
    print("Report:", REPORT)
    print("NOTE: raw segment reassembly only; no field-regenerating serialization occurred.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
