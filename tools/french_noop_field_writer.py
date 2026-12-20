#!/usr/bin/env python3
"""Build a field-regenerated no-op French subtitle package.

This is the first actual field writer. It regenerates indexed header fields,
fragment records, table count/descriptors, and entry-directory records from
the audited field model. It copies opaque prefix/tail and encoded text bytes
verbatim. The immutable source package and French CSV are never modified.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import struct
from pathlib import Path

from french_decode_validation import MARKER, DecodeError, decode_fragments, decode_table

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
CSV_PATH = ROOT / "extracted" / "LocalizationPackage_French_Subtitles.csv"
MODEL_PATH = ROOT / "extracted" / "french_field_model.json"
AUDIT_PATH = ROOT / "extracted" / "french_field_model_audit.json"
OWNERSHIP_PATH = ROOT / "extracted" / "french_byte_ownership_map.json"
OUT = ROOT / "roundtrip_tests" / "french_noop_field_writer.bin"
REPORT = ROOT / "roundtrip_tests" / "french_noop_field_writer.json"
EXPECTED_SHA256 = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"


class WriterError(Exception):
    pass


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise WriterError(message)


def u16(value: int, label: str) -> bytes:
    require(0 <= int(value) <= 0xFFFF, f"{label} does not fit UInt16: {value}")
    return struct.pack(">H", int(value))


def u32(value: int, label: str) -> bytes:
    require(0 <= int(value) <= 0xFFFFFFFF, f"{label} does not fit UInt32: {value}")
    return struct.pack(">I", int(value))


def csv_rows() -> dict[tuple[int, int], str]:
    rows: dict[tuple[int, int], str] = {}
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        require({"table", "string_id", "text"}.issubset(reader.fieldnames or []),
                "French CSV schema mismatch")
        for line, row in enumerate(reader, 2):
            key = (int(row["table"]), int(row["string_id"]))
            require(key not in rows, f"Duplicate French CSV key at line {line}")
            rows[key] = row.get("text") or ""
    return rows


def place(target: bytearray, occupied: bytearray, start: int, raw: bytes, label: str) -> None:
    end = start + len(raw)
    require(start >= 0 and end <= len(target), f"{label} outside output bounds")
    require(not any(occupied[start:end]), f"{label} overlaps an already written region")
    target[start:end] = raw
    occupied[start:end] = b"\x01" * len(raw)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Regenerate a no-op French package from the audited field model."
    )
    parser.add_argument("--input", type=Path, default=SOURCE,
                        help="French package to parse (must match the audited baseline SHA-256).")
    parser.add_argument("--output", type=Path, default=OUT,
                        help="New output path; must not overwrite the input or immutable baseline.")
    args = parser.parse_args()
    input_path = args.input.expanduser()
    output_path = args.output.expanduser()
    report_path = output_path.with_suffix(".json")

    for required_path in (SOURCE, input_path, CSV_PATH, MODEL_PATH, AUDIT_PATH, OWNERSHIP_PATH):
        require(required_path.is_file(), f"Required French-only input missing: {required_path}")
    require(input_path.resolve() != output_path.resolve(),
            "Output path must differ from input path")
    require(output_path.resolve() != SOURCE.resolve(),
            "Refusing to overwrite immutable baseline package")

    baseline = SOURCE.read_bytes()
    require(len(baseline) == 140554 and sha(baseline) == EXPECTED_SHA256,
            "Immutable French baseline size/SHA-256 mismatch")
    source = input_path.read_bytes()
    source_sha = sha(source)
    require(len(source) == 140554 and source_sha == EXPECTED_SHA256,
            "Input package does not match the audited French baseline")

    model = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    audit = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
    ownership = json.loads(OWNERSHIP_PATH.read_text(encoding="utf-8"))
    require(model.get("status") == "FIELD_MODEL_PARSED", "Field model is not parsed")
    require(audit.get("status") == "FIELD_MODEL_AUDIT_PASSED", "Independent field audit has not passed")
    require(audit.get("source_sha256") == source_sha, "Audit/source hash mismatch")
    require(ownership.get("status") == "BYTE_OWNERSHIP_MAP_COMPLETE",
            "Byte ownership map is not complete")
    require(ownership.get("source_package_sha256") == source_sha,
            "Ownership/source hash mismatch")

    marker_pos = source.find(MARKER)
    require(marker_pos >= 0 and source.find(MARKER, marker_pos + 1) < 0,
            "Indexed-data marker missing or ambiguous")
    indexed_start = marker_pos + 8
    indexed_source = source[indexed_start:]
    require(model.get("indexed_data_offset") == indexed_start,
            "Field-model indexed-data offset mismatch")

    # The prefix includes the package signature, resource header, marker and
    # indexed-length field. It is deliberately opaque and copied unchanged.
    prefix = source[:indexed_start]
    target = bytearray(len(source))
    occupied = bytearray(len(source))
    place(target, occupied, 0, prefix, "opaque package prefix")

    # Regenerate indexed header and all fragment records from decoded fields.
    header = model["indexed_header"]
    max_index_size = int(header["max_index_size"])
    fragment_count = int(header["fragment_count"])
    fragment_records = model["fragment_table"]["records"]
    require(len(fragment_records) == fragment_count, "Fragment record count mismatch")
    indexed_header = u16(max_index_size, "max_index_size") + u16(fragment_count, "fragment_count")
    require(indexed_header.hex() == header["raw_hex"], "Regenerated indexed header differs from baseline")
    place(target, occupied, indexed_start, indexed_header, "indexed header")

    frag_start = int(model["fragment_table"]["indexed_start"])
    frag_end = int(model["fragment_table"]["indexed_end_exclusive"])
    require(frag_start == 4 and frag_end == frag_start + fragment_count * 4,
            "Fragment table bounds are inconsistent")
    fragment_bytes = bytearray()
    for i, rec in enumerate(fragment_records):
        require(int(rec["index"]) == i, f"Fragment order mismatch at {i}")
        record = u16(rec["right"], f"fragment {i} right") + u16(rec["left"], f"fragment {i} left")
        require(record.hex() == rec["raw_hex"], f"Fragment raw-field mismatch at {i}")
        fragment_bytes.extend(record)
    require(sha(bytes(fragment_bytes)) == model["fragment_table"]["raw_sha256"],
            "Regenerated fragment-table hash mismatch")
    place(target, occupied, indexed_start + frag_start, bytes(fragment_bytes), "fragment table")

    table_count = int(model["table_count"]["value"])
    require(table_count == 4 == int(model["descriptors"]["count"]),
            "Original four-table invariant failed")
    count_start = int(model["table_count"]["indexed_start"])
    count_raw = u16(table_count, "table_count")
    require(count_raw.hex() == model["table_count"]["raw_hex"],
            "Regenerated table count differs from baseline")
    place(target, occupied, indexed_start + count_start, count_raw, "table count")

    descriptor_start = int(model["descriptors"]["indexed_start"])
    descriptor_bytes = bytearray()
    for ti, table in enumerate(model["tables"]):
        d = table["descriptor"]
        raw = (u32(d["first_string_id"], f"table {ti} first ID")
               + u32(d["text_offset"], f"table {ti} text offset")
               + u32(d["entries_offset"], f"table {ti} entries offset"))
        require(raw.hex() == d["raw_hex"], f"Table {ti} descriptor raw-field mismatch")
        descriptor_bytes.extend(raw)
    require(sha(bytes(descriptor_bytes)) == model["descriptors"]["raw_sha256"],
            "Regenerated descriptor-array hash mismatch")
    place(target, occupied, indexed_start + descriptor_start,
          bytes(descriptor_bytes), "table descriptors")

    # Rebuild each directory from semantic values, not copied directory blobs.
    for ti, table in enumerate(model["tables"]):
        directory = table["entry_directory"]
        records = directory["records"]
        require(len(records) == int(directory["record_count"]),
                f"Table {ti} directory record count mismatch")
        additional_count = len(records) - 1
        directory_bytes = bytearray(
            u16(additional_count, f"table {ti} additional count")
            + u16(directory["first_end_offset"], f"table {ti} first EndOffset")
        )
        require(additional_count == int(directory["additional_count"]),
                f"Table {ti} additional-count mismatch")
        first_id = int(table["descriptor"]["first_string_id"])
        previous_id = first_id
        previous_end = int(directory["first_end_offset"])
        for ri, rec in enumerate(records):
            if ri == 0:
                require(int(rec["string_id"]) == first_id, f"Table {ti} first ID mismatch")
                require(rec["raw_hex"] == directory_bytes.hex(),
                        f"Table {ti} first directory record mismatch")
                continue
            sid = int(rec["string_id"])
            end_offset = int(rec["end_offset"])
            id_offset = sid - first_id
            require(sid > previous_id, f"Table {ti} IDs are not strictly increasing")
            require(end_offset >= previous_end, f"Table {ti} EndOffsets are not monotonic")
            record = u16(id_offset, f"table {ti} ID offset {ri}") + u16(
                end_offset, f"table {ti} EndOffset {ri}"
            )
            require(record.hex() == rec["raw_hex"],
                    f"Table {ti} directory raw-field mismatch at record {ri}")
            directory_bytes.extend(record)
            previous_id, previous_end = sid, end_offset

        require(len(directory_bytes) == int(directory["indexed_end_exclusive"]) -
                int(directory["indexed_start"]),
                f"Table {ti} directory byte length mismatch")
        require(sha(bytes(directory_bytes)) == directory["raw_sha256"],
                f"Table {ti} regenerated directory hash mismatch")
        place(target, occupied, indexed_start + int(directory["indexed_start"]),
              bytes(directory_bytes), f"table {ti} entry directory")

    # Encoded text is intentionally not re-encoded: preserve each exact source
    # span, including any multi-byte token boundary behavior.
    for ti, table in enumerate(model["tables"]):
        text_meta = table["encoded_text"]
        start = int(text_meta["indexed_start"])
        length = int(text_meta["byte_length"])
        raw_text = indexed_source[start:start + length]
        require(len(raw_text) == length, f"Table {ti} text source slice is truncated")
        require(sha(raw_text) == text_meta["raw_sha256"],
                f"Table {ti} source text hash mismatch")
        place(target, occupied, indexed_start + start, raw_text, f"table {ti} encoded text")

    # Preserve every opaque/unknown ownership range byte-for-byte.
    opaque_count = 0
    opaque_bytes = 0
    for seg in ownership["segments"]:
        if str(seg.get("kind", "")).lower() != "unknown_preserve":
            continue
        start = int(seg["package_start"])
        end = int(seg["package_end_exclusive"])
        raw = source[start:end]
        require(len(raw) == int(seg["length"]) and sha(raw) == seg["sha256"],
                f"Opaque source segment verification failed: {seg['owner']}")
        if end <= indexed_start:
            # The complete package prefix was already emitted as one opaque
            # framing unit. Verify this ownership subrange against those bytes
            # instead of assigning the same output bytes a second time.
            require(bytes(target[start:end]) == raw and all(occupied[start:end]),
                    f"Opaque prefix is not already preserved: {seg['owner']}")
        else:
            place(target, occupied, start, raw, str(seg["owner"]))
        opaque_count += 1
        opaque_bytes += len(raw)
    require(opaque_count == 2 and opaque_bytes == 180,
            "Expected 2 opaque ranges / 180 bytes was not preserved")

    # No output byte may be left implicit or assigned twice.
    missing = [i for i, flag in enumerate(occupied) if not flag]
    require(not missing, f"Unassigned output bytes remain: {missing[:8]}")
    output = bytes(target)

    # Parse the newly built candidate independently before committing it.
    out_indexed = output[indexed_start:]
    out_max, out_frag_count = struct.unpack_from(">HH", out_indexed, 0)
    require((out_max, out_frag_count) == (max_index_size, fragment_count),
            "Output indexed header failed parse")
    out_fragments = decode_fragments(out_indexed, out_frag_count)
    out_table_count_pos = 4 + out_frag_count * 4
    out_table_count = struct.unpack_from(">H", out_indexed, out_table_count_pos)[0]
    out_desc_start = out_table_count_pos + 2
    require(out_table_count == table_count, "Output table count failed parse")
    csv = csv_rows()
    seen = set()
    for ti in range(out_table_count):
        first_id, text_offset, entries_offset = struct.unpack_from(
            ">III", out_indexed, out_desc_start + ti * 12
        )
        rows = decode_table(
            out_indexed, first_id, text_offset, entries_offset,
            out_max, out_max * 255, out_fragments
        )
        expected_records = model["tables"][ti]["entry_directory"]["records"]
        require(len(rows) == len(expected_records), f"Output table {ti} row count mismatch")
        for row, rec in zip(rows, expected_records):
            sid = int(rec["string_id"])
            require(row["string_id"] == sid, f"Output String ID mismatch: table {ti}, {sid}")
            require((ti, sid) in csv and row["text"] == csv[(ti, sid)],
                    f"Output French text mismatch: table {ti}, {sid}")
            require((ti, sid) not in seen, f"Duplicate output key: {(ti, sid)}")
            seen.add((ti, sid))
    require(seen == set(csv), "Output French key set differs from CSV")

    # Exact identity is the strict no-op target. This also proves all regenerated
    # field encodings match the original representation for this baseline.
    require(len(output) == len(source), "Output package length changed")
    output_sha = sha(output)
    require(output == source, "Field-regenerated no-op output is not byte-identical to source")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(output)
    report = {
        "status": "FIELD_NOOP_WRITE_VERIFIED",
        "source_bytes": len(source),
        "output_bytes": len(output),
        "source_sha256": source_sha,
        "output_sha256": output_sha,
        "byte_identical_to_source": True,
        "fields_regenerated": [
            "indexed header",
            "fragment records",
            "table count",
            "four table descriptors",
            "four entry directories",
        ],
        "raw_regions_preserved": [
            "opaque 164-byte package prefix",
            "all four encoded text spans",
            "opaque 16-byte indexed tail",
        ],
        "opaque_ranges": opaque_count,
        "opaque_bytes": opaque_bytes,
        "assigned_output_bytes": sum(occupied),
        "french_csv_rows_verified": len(seen),
        "fragment_count": fragment_count,
        "table_count": table_count,
        "limitations": [
            "No French text was re-encoded or modified.",
            "No Arabic text, new fragments, table splitting, or Forge replacement was attempted.",
            "This verifies a no-op payload writer only, not game acceptance or Arabic rendering.",
        ],
    }
    report["input_path"] = str(input_path)
    report["output_path"] = str(output_path)
    REPORT_PATH = report_path
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", report["status"])
    print("Source/output bytes:", len(source), "/", len(output))
    print("Source SHA-256:", source_sha)
    print("Output SHA-256:", output_sha)
    print("BYTE_IDENTICAL_TO_SOURCE:", output == source)
    print("Regenerated: indexed header, fragments, table count, descriptors, directories")
    print("Preserved opaque bytes:", opaque_bytes, "| opaque ranges:", opaque_count)
    print("French rows independently decoded:", len(seen))
    print("Input:", input_path)
    print("Output:", output_path)
    print("Report:", report_path)
    print("No-op field writer complete; no source or CSV bytes modified.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (WriterError, KeyError, TypeError, ValueError, struct.error, DecodeError) as exc:
        raise SystemExit(f"FIELD WRITER FAILED: {exc}")
