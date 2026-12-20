#!/usr/bin/env python3
"""Synthetic append-only Arabic leaf-fragment roundtrip test.

Creates a NEW test payload/package under roundtrip_tests. It never edits the
immutable French baseline, the French CSV, Forge archives, or installed game.
It appends the 89 audited BMP leaf records, shifts the existing indexed region,
updates the four descriptor offsets, and adjusts the embedded length field
whose observed value equals indexed-data length minus the preserved 16-byte
tail. It then reparses and verifies all French rows and opaque regions.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import struct
from pathlib import Path

from french_decode_validation import MARKER, decode_fragments, decode_table

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
CSV_PATH = ROOT / "extracted" / "LocalizationPackage_French_Subtitles.csv"
CAPACITY = ROOT / "extracted" / "arabic_fragment_capacity_audit.json"
OUT = ROOT / "roundtrip_tests" / "arabic_leaf_append_test.bin"
REPORT = ROOT / "roundtrip_tests" / "arabic_leaf_append_test.json"
EXPECTED_SHA = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"
OPAQUE_TAIL_BYTES = 16


class TestError(Exception):
    pass


def require(ok: bool, message: str) -> None:
    if not ok:
        raise TestError(message)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read_csv() -> dict[tuple[int, int], str]:
    rows: dict[tuple[int, int], str] = {}
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        require({"table", "string_id", "text"}.issubset(reader.fieldnames or []),
                "French CSV schema mismatch")
        for line, row in enumerate(reader, 2):
            key = (int(row["table"]), int(row["string_id"]))
            require(key not in rows, f"Duplicate French key at line {line}")
            rows[key] = row.get("text") or ""
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description="Append-only synthetic Arabic leaf roundtrip test.")
    ap.add_argument("--output", type=Path, default=OUT)
    args = ap.parse_args()
    output_path = args.output.expanduser().resolve()

    require(SOURCE.is_file() and CSV_PATH.is_file() and CAPACITY.is_file(),
            "Required French baseline, CSV, or Arabic capacity report is missing")
    require(output_path != SOURCE.resolve(), "Refusing to overwrite immutable source")
    source = SOURCE.read_bytes()
    require(len(source) == 140554 and sha(source) == EXPECTED_SHA,
            "Immutable French baseline size/SHA mismatch")
    capacity = json.loads(CAPACITY.read_text(encoding="utf-8"))
    require(capacity.get("status") == "ARABIC_FRAGMENT_CAPACITY_AUDIT_COMPLETE",
            "Arabic capacity audit status is not complete")
    require(capacity.get("all_capacity_checks_pass") is True,
            "Arabic capacity checks did not all pass")
    require(capacity.get("source_sha256") == EXPECTED_SHA,
            "Capacity report does not match immutable French source")

    marker = source.find(MARKER)
    require(marker >= 0 and source.find(MARKER, marker + 1) < 0,
            "Indexed marker missing or ambiguous")
    indexed_start = marker + 8
    data = source[indexed_start:]
    require(len(data) > OPAQUE_TAIL_BYTES + 4, "Indexed data too short")
    old_max, old_count = struct.unpack_from(">HH", data, 0)
    require(old_count == int(capacity["existing_fragment_count"]),
            "Capacity report fragment count mismatch")
    require(old_max == int(capacity["max_index_size"]),
            "Capacity report max_index_size mismatch")

    old_fragment_end = 4 + old_count * 4
    require(old_fragment_end + 2 <= len(data) - OPAQUE_TAIL_BYTES,
            "Fragment table overlaps table metadata or opaque tail")
    old_table_count = struct.unpack_from(">H", data, old_fragment_end)[0]
    require(old_table_count == 4, "Expected original four-table layout")
    old_desc_start = old_fragment_end + 2
    old_desc_end = old_desc_start + old_table_count * 12
    require(old_desc_end <= len(data) - OPAQUE_TAIL_BYTES,
            "Descriptor array exceeds indexed core")

    old_descriptors = [
        struct.unpack_from(">III", data, old_desc_start + i * 12)
        for i in range(old_table_count)
    ]
    old_tail = data[-OPAQUE_TAIL_BYTES:]
    old_core = data[:-OPAQUE_TAIL_BYTES]

    # Recreate the audited append plan from the JSON report. Existing fragment
    # order is immutable; new single-codepoint leaves are appended after it.
    plan = capacity.get("hypothetical_append_plan", [])
    require(len(plan) == 89, f"Expected 89 audited leaf records, got {len(plan)}")
    new_records = bytearray()
    for offset, item in enumerate(plan):
        index = old_count + offset
        cp = int(item["codepoint"])
        require(int(item["fragment_index"]) == index,
                f"Non-contiguous planned fragment index at {offset}")
        require(int(item["record_right_u16"]) == cp and int(item["record_left_u16"]) == 0,
                f"Unexpected leaf record plan at U+{cp:04X}")
        new_records.extend(struct.pack(">HH", cp, 0))
    new_count = old_count + len(plan)
    require(new_count == 3200 and new_count <= 0xFFFF, "New fragment count invalid")
    delta = len(new_records)
    require(delta == 356, f"Unexpected appended fragment byte count: {delta}")

    # Build a synthetic indexed-data body. The original table count, descriptors,
    # directories, text streams and opaque tail retain their order and bytes;
    # only descriptor offsets are shifted by the inserted fragment records.
    new_data = bytearray()
    new_data.extend(struct.pack(">HH", old_max, new_count))
    new_data.extend(data[4:old_fragment_end])
    new_data.extend(new_records)
    new_data.extend(data[old_fragment_end:-OPAQUE_TAIL_BYTES])
    new_data.extend(old_tail)

    new_desc_start = 4 + new_count * 4 + 2
    require(struct.unpack_from(">H", new_data, 4 + new_count * 4)[0] == 4,
            "Shifted table count failed")
    patched_descriptors = []
    for i, (first_id, text_offset, entries_offset) in enumerate(old_descriptors):
        patched = (first_id, text_offset + delta, entries_offset + delta)
        struct.pack_into(">III", new_data, new_desc_start + i * 12, *patched)
        patched_descriptors.append(patched)

    # The observed embedded length is little-endian and equals indexed-data
    # physical length minus the preserved 16-byte opaque tail on this resource.
    old_embedded_length = struct.unpack_from("<I", source, marker + 4)[0]
    require(old_embedded_length == len(data) - OPAQUE_TAIL_BYTES,
            "Embedded-length invariant changed; refusing to rewrite framing")
    new_embedded_length = old_embedded_length + delta
    package = bytearray(source[:indexed_start])
    struct.pack_into("<I", package, marker + 4, new_embedded_length)
    package.extend(new_data)
    output = bytes(package)

    # Validate all appended leaf records through the same recursive fragment
    # decoder used for the original French package.
    out_marker = output.find(MARKER)
    out_data = output[out_marker + 8:]
    out_max, out_count = struct.unpack_from(">HH", out_data, 0)
    require((out_max, out_count) == (old_max, new_count),
            "Output indexed header did not parse as expected")
    out_fragments = decode_fragments(out_data, out_count)
    for offset, item in enumerate(plan):
        index = old_count + offset
        expected = chr(int(item["codepoint"]))
        require(out_fragments[index] == expected,
                f"Appended fragment {index} did not decode to U+{int(item['codepoint']):04X}")

    # Verify original fragment records are byte-identical and all French
    # String IDs/text still decode to the French CSV after offset adjustment.
    require(out_data[4:4 + old_count * 4] == data[4:old_fragment_end],
            "Original fragment records changed")
    out_table_count_pos = 4 + out_count * 4
    out_table_count = struct.unpack_from(">H", out_data, out_table_count_pos)[0]
    require(out_table_count == old_table_count, "Output table count mismatch")
    out_desc_pos = out_table_count_pos + 2
    csv = read_csv()
    seen: set[tuple[int, int]] = set()
    french_rows = 0
    for ti in range(out_table_count):
        first_id, text_offset, entries_offset = struct.unpack_from(
            ">III", out_data, out_desc_pos + ti * 12
        )
        require((first_id, text_offset, entries_offset) == patched_descriptors[ti],
                f"Patched descriptor mismatch for table {ti}")
        old_first, old_text, old_entries = old_descriptors[ti]
        require((first_id, text_offset, entries_offset) ==
                (old_first, old_text + delta, old_entries + delta),
                f"Descriptor shift mismatch for table {ti}")
        rows = decode_table(
            out_data, first_id, text_offset, entries_offset,
            out_max, out_max * 255, out_fragments
        )
        for row in rows:
            key = (ti, int(row["string_id"]))
            require(key in csv, f"French CSV key missing after append: {key}")
            require(row["text"] == csv[key], f"French text changed after append: {key}")
            require(key not in seen, f"Duplicate French key after append: {key}")
            seen.add(key)
            french_rows += 1
    require(seen == set(csv), "Output French key set differs from CSV")
    require(french_rows == 4925, f"Unexpected French row count: {french_rows}")

    # Preserve all original table directory bytes and text bytes at shifted
    # positions. The final 16 opaque bytes remain exact.
    for ti, (first_id, old_text, old_entries) in enumerate(old_descriptors):
        add_count = struct.unpack_from(">H", data, old_entries)[0]
        directory_len = 4 + add_count * 4
        require(
            out_data[old_entries + delta:old_entries + delta + directory_len] ==
            data[old_entries:old_entries + directory_len],
            f"Table {ti} entry directory bytes changed"
        )
        text_end = struct.unpack_from(">H", data, old_entries + 2)[0]
        # All end offsets are UInt16; the last directory record carries the
        # final declared text boundary for the table.
        if add_count:
            last_end = struct.unpack_from(">H", data, old_entries + 4 + (add_count - 1) * 4 + 2)[0]
        else:
            last_end = text_end
        require(
            out_data[old_text + delta:old_text + delta + last_end] ==
            data[old_text:old_text + last_end],
            f"Table {ti} encoded French text bytes changed"
        )
    require(out_data[-OPAQUE_TAIL_BYTES:] == old_tail,
            "Opaque 16-byte indexed tail changed")
    require(output[:marker] == source[:marker],
            "Unexpected bytes before indexed marker changed")
    require(len(output) == len(source) + delta,
            "Output package length mismatch")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    report_path = output_path.with_suffix(".json")
    output_path.write_bytes(output)
    report = {
        "status": "ARABIC_LEAF_APPEND_ROUNDTRIP_PASSED",
        "source_sha256": sha(source),
        "output_sha256": sha(output),
        "source_bytes": len(source),
        "output_bytes": len(output),
        "package_growth_bytes": delta,
        "original_fragment_count": old_count,
        "appended_leaf_count": len(plan),
        "new_fragment_count": new_count,
        "appended_fragments_decode_correctly": True,
        "original_fragment_records_byte_identical": True,
        "table_count": out_table_count,
        "descriptors_shifted_by": delta,
        "french_rows_verified": french_rows,
        "french_ids_and_text_match_csv": True,
        "original_directories_and_encoded_text_preserved": True,
        "opaque_tail_preserved": True,
        "prefix_bytes_before_embedded_length_preserved": True,
        "embedded_length_old": old_embedded_length,
        "embedded_length_new": new_embedded_length,
        "embedded_length_adjustment_basis": "Observed invariant: embedded length equals indexed-data length minus the preserved 16-byte tail; test refuses to proceed if this invariant differs.",
        "output_path": str(output_path),
        "limitations": [
            "Synthetic payload/package test only; not inserted into a Forge archive and not tested in the game.",
            "The 89 direct leaf records follow the observed (codepoint, zero) fragment pattern; acceptance by the game engine remains unverified.",
            "This test does not add Arabic text tokens to any String ID and does not test shaping, RTL, BiDi, or font glyph coverage.",
            "The embedded length field adjustment is based on the observed invariant for this French resource; it is not a general Forge serializer.",
            "Only the French Subtitles package and French CSV are used as source data; no English localization is read.",
            "The immutable source package and CSV are never modified."
        ]
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", report["status"])
    print("Original/new fragments:", old_count, "/", new_count)
    print("Appended Arabic leaf records:", len(plan))
    print("Package growth:", delta, "bytes")
    print("Appended fragments decode correctly: True")
    print("Original fragment records byte-identical: True")
    print("French IDs/text verified:", french_rows, "| ALL MATCH CSV: True")
    print("Directories/text spans preserved: True")
    print("Opaque tail preserved: True")
    print("Output:", output_path)
    print("Report:", report_path)
    print("Synthetic append-only roundtrip complete; immutable baseline untouched.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (TestError, KeyError, TypeError, ValueError, struct.error) as exc:
        raise SystemExit(f"ARABIC LEAF APPEND TEST FAILED: {exc}")
