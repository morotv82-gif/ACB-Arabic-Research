#!/usr/bin/env python3
"""Build and independently round-trip an Arabic five-table subtitle candidate.

This writes only a new candidate under roundtrip_tests. It never edits the
French baseline, Arabic CSV, or Forge archive. The original source table 2 is
split into two output tables to keep each EndOffset within UInt16.
"""
from __future__ import annotations

import csv
import hashlib
import json
import struct
from pathlib import Path

from french_decode_validation import MARKER, DecodeError, decode_fragments, decode_table

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
ARABIC_CSV = ROOT / "github" / "Arabic_Translation_Full.csv"
PREFLIGHT = ROOT / "extracted" / "arabic_composite_compression_preflight.json"
OUT = ROOT / "roundtrip_tests" / "Arabic_Translation_Five_Table_Candidate.bin"
REPORT = ROOT / "roundtrip_tests" / "Arabic_Translation_Five_Table_Candidate.json"
EXPECTED_SOURCE_SHA = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"
EXPECTED_ROWS = 4925
EXPECTED_OLD_FRAGMENTS = 3111
EXPECTED_FRAGMENTS = 15681
EXPECTED_TABLE_ROWS = [18, 156, 1433, 1704, 1614]
SPLIT_AT = 1433
OPAQUE_TAIL_BYTES = 16


class BuildError(Exception):
    pass


def require(ok: bool, message: str) -> None:
    if not ok:
        raise BuildError(message)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def u16(value: int, label: str) -> bytes:
    require(0 <= int(value) <= 0xFFFF, f"{label} does not fit UInt16: {value}")
    return struct.pack(">H", int(value))


def u32(value: int, label: str) -> bytes:
    require(0 <= int(value) <= 0xFFFFFFFF, f"{label} does not fit UInt32: {value}")
    return struct.pack(">I", int(value))


def read_arabic_csv() -> dict[tuple[int, int], str]:
    rows: dict[tuple[int, int], str] = {}
    with ARABIC_CSV.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        require({"table", "string_id", "arabic_text"}.issubset(reader.fieldnames or []),
                f"Arabic CSV schema mismatch: {reader.fieldnames}")
        for line, row in enumerate(reader, 2):
            key = (int(row["table"]), int(row["string_id"]))
            require(key not in rows, f"Duplicate Arabic CSV key at line {line}: {key}")
            text = row.get("arabic_text") or ""
            require(bool(text.strip()), f"Empty Arabic translation at line {line}: {key}")
            rows[key] = text
    require(len(rows) == EXPECTED_ROWS, f"Expected {EXPECTED_ROWS} Arabic rows, got {len(rows)}")
    return rows


def encode_ref(ref: int, max_index_size: int, fragment_count: int) -> bytes:
    require(0 < ref < fragment_count, f"Invalid/reserved fragment reference: {ref}")
    code = ref - 1
    if code < max_index_size:
        return bytes((code,))
    index_mask = max_index_size * 255
    wide = code + index_mask
    if wide <= 0xFEFF:
        return struct.pack(">H", wide)
    if code <= 0x7FFF:
        return b"\xff" + struct.pack(">h", code)
    raise BuildError(f"Fragment reference cannot be encoded: {ref}")


def load_fragment_records(data: bytes, old_count: int, preflight: dict) -> bytes:
    require(old_count == EXPECTED_OLD_FRAGMENTS, f"Unexpected original fragment count: {old_count}")
    records = preflight.get("appended_fragment_records")
    require(isinstance(records, list), "Preflight appended_fragment_records missing")
    require(len(records) == EXPECTED_FRAGMENTS - old_count,
            f"Unexpected appended fragment count: {len(records)}")
    raw = bytearray(data[4:4 + old_count * 4])
    require(len(raw) == old_count * 4, "Original fragment table is truncated")
    for offset, item in enumerate(records):
        index = int(item["index"])
        right, left = int(item["right"]), int(item["left"])
        require(index == old_count + offset, f"Non-contiguous appended fragment index: {index}")
        if left == 0:
            require(0 < right <= 0xFFFF,
                    f"Fragment {index} has invalid Unicode leaf code point: {right}")
        else:
            require(0 <= right < index and 0 < left < index,
                    f"Fragment {index} has forward/out-of-range composite child reference")
        raw.extend(u16(right, f"fragment {index} right"))
        raw.extend(u16(left, f"fragment {index} left"))
    require(len(raw) == EXPECTED_FRAGMENTS * 4, "Final fragment table byte length mismatch")
    return bytes(raw)


def main() -> int:
    for path in (SOURCE, ARABIC_CSV, PREFLIGHT):
        require(path.is_file(), f"Required input missing: {path}")
    require(OUT.resolve() != SOURCE.resolve(), "Output path aliases immutable source")

    source = SOURCE.read_bytes()
    require(sha(source) == EXPECTED_SOURCE_SHA, "French baseline SHA-256 mismatch")
    marker_pos = source.find(MARKER)
    require(marker_pos >= 0 and source.find(MARKER, marker_pos + 1) < 0,
            "French indexed-data marker missing or ambiguous")
    indexed_start = marker_pos + 8
    source_data = source[indexed_start:]
    require(len(source_data) > OPAQUE_TAIL_BYTES + 4, "Source indexed data is truncated")
    old_embedded_length = struct.unpack_from("<I", source, marker_pos + 4)[0]
    require(old_embedded_length == len(source_data) - OPAQUE_TAIL_BYTES,
            "Embedded indexed length does not match audited French framing")

    max_index_size, old_count = struct.unpack_from(">HH", source_data, 0)
    require(max_index_size == 245, f"Unexpected max_index_size: {max_index_size}")
    preflight = json.loads(PREFLIGHT.read_text(encoding="utf-8"))
    require(preflight.get("status") == "ARABIC_COMPOSITE_COMPRESSION_PREFLIGHT_COMPLETE",
            "Arabic compression preflight is not complete")
    require(preflight.get("source_sha256") == EXPECTED_SOURCE_SHA,
            "Preflight was generated from a different French baseline")
    require(int(preflight.get("original_fragment_count", -1)) == old_count,
            "Preflight/original fragment count mismatch")
    require(int(preflight.get("final_fragment_count", -1)) == EXPECTED_FRAGMENTS,
            "Unexpected preflight final fragment count")

    fragment_bytes = load_fragment_records(source_data, old_count, preflight)
    fragment_data = bytearray(4 + len(fragment_bytes))
    fragment_data[:4] = u16(max_index_size, "max_index_size") + u16(
        EXPECTED_FRAGMENTS, "fragment_count"
    )
    fragment_data[4:] = fragment_bytes
    fragments = decode_fragments(bytes(fragment_data), EXPECTED_FRAGMENTS)

    arabic_rows = read_arabic_csv()
    source_tables = preflight.get("encoded_rows_by_source_table")
    require(isinstance(source_tables, list) and len(source_tables) == 4,
            "Preflight must contain exactly four original source tables")
    require([len(x) for x in source_tables] == [18, 156, 3137, 1614],
            "Preflight source-table row counts changed")

    table_specs = [
        (0, source_tables[0]),
        (1, source_tables[1]),
        (2, source_tables[2][:SPLIT_AT]),
        (2, source_tables[2][SPLIT_AT:]),
        (3, source_tables[3]),
    ]
    require([len(rows) for _, rows in table_specs] == EXPECTED_TABLE_ROWS,
            "Five-table partition row counts mismatch")

    encoded_tables = []
    table_reports = []
    seen_source_keys = set()
    for output_index, (source_index, rows) in enumerate(table_specs):
        require(bool(rows), f"Output table {output_index} is empty")
        ids = [int(row["string_id"]) for row in rows]
        require(all(ids[i] < ids[i + 1] for i in range(len(ids) - 1)),
                f"Output table {output_index} IDs are not strictly increasing")
        first_id = ids[0]
        require(all(0 <= sid - first_id <= 0xFFFF for sid in ids),
                f"Output table {output_index} ID delta exceeds UInt16")
        encoded_rows = []
        cumulative = 0
        ends = []
        for row in rows:
            sid = int(row["string_id"])
            key = (source_index, sid)
            require(key in arabic_rows, f"Arabic CSV row missing: {key}")
            require(key not in seen_source_keys, f"Duplicate source row: {key}")
            seen_source_keys.add(key)
            refs = [int(x) for x in row["fragment_refs"]]
            require(bool(refs), f"Empty fragment sequence: {key}")
            raw = b"".join(encode_ref(ref, max_index_size, EXPECTED_FRAGMENTS) for ref in refs)
            require(raw, f"Empty encoded string: {key}")
            encoded_rows.append(raw)
            cumulative += len(raw)
            require(cumulative <= 0xFFFF,
                    f"Output table {output_index} text span exceeds UInt16: {cumulative}")
            ends.append(cumulative)
        directory = bytearray()
        directory.extend(u16(len(rows) - 1, f"table {output_index} additional count"))
        directory.extend(u16(ends[0], f"table {output_index} first EndOffset"))
        for row_index in range(1, len(rows)):
            sid = ids[row_index]
            directory.extend(u16(sid - first_id, f"table {output_index} ID delta"))
            directory.extend(u16(ends[row_index], f"table {output_index} EndOffset"))
        encoded_text = b"".join(encoded_rows)
        require(len(encoded_text) == ends[-1], f"Table {output_index} text length mismatch")
        encoded_tables.append({
            "first_id": first_id,
            "directory": bytes(directory),
            "text": encoded_text,
            "rows": rows,
            "source_table": source_index,
            "ends": ends,
        })
        table_reports.append({
            "output_table": output_index,
            "source_table": source_index,
            "rows": len(rows),
            "first_id": first_id,
            "last_id": ids[-1],
            "directory_bytes": len(directory),
            "text_bytes": len(encoded_text),
            "max_end_offset": ends[-1],
        })

    require(len(seen_source_keys) == EXPECTED_ROWS, "Not all Arabic CSV rows were consumed")
    require(seen_source_keys == set(arabic_rows), "Preflight keys differ from Arabic CSV key set")

    table_count = len(encoded_tables)
    fixed_size = 4 + EXPECTED_FRAGMENTS * 4 + 2 + table_count * 12
    cursor = fixed_size
    descriptors = []
    for table in encoded_tables:
        entries_offset = cursor
        cursor += len(table["directory"])
        table["entries_offset"] = entries_offset
        descriptors.append((table["first_id"], 0, entries_offset))
    for index, table in enumerate(encoded_tables):
        text_offset = cursor
        table["text_offset"] = text_offset
        descriptors[index] = (table["first_id"], text_offset, table["entries_offset"])
        cursor += len(table["text"])

    tail = source_data[-OPAQUE_TAIL_BYTES:]
    indexed = bytearray(cursor + len(tail))
    indexed[0:4] = u16(max_index_size, "max_index_size") + u16(
        EXPECTED_FRAGMENTS, "fragment_count"
    )
    indexed[4:4 + len(fragment_bytes)] = fragment_bytes
    count_pos = 4 + EXPECTED_FRAGMENTS * 4
    indexed[count_pos:count_pos + 2] = u16(table_count, "table_count")
    descriptor_pos = count_pos + 2
    for index, (first_id, text_offset, entries_offset) in enumerate(descriptors):
        raw = u32(first_id, "first string ID") + u32(text_offset, "text offset") + u32(
            entries_offset, "entries offset"
        )
        start = descriptor_pos + index * 12
        indexed[start:start + 12] = raw
    for table in encoded_tables:
        a = table["entries_offset"]
        indexed[a:a + len(table["directory"])] = table["directory"]
        b = table["text_offset"]
        indexed[b:b + len(table["text"])] = table["text"]
    indexed[cursor:] = tail

    # Update only the known little-endian indexed-length field in the copied prefix.
    prefix = bytearray(source[:indexed_start])
    struct.pack_into("<I", prefix, marker_pos + 4, len(indexed) - OPAQUE_TAIL_BYTES)
    output = bytes(prefix) + bytes(indexed)
    require(output[:marker_pos] == source[:marker_pos], "Opaque prefix before marker changed")
    require(output[marker_pos:marker_pos + 4] == source[marker_pos:marker_pos + 4],
            "Marker bytes changed")
    require(output[-OPAQUE_TAIL_BYTES:] == tail, "Opaque indexed tail changed")

    # Independent decode of the serialized candidate.
    out_marker = output.find(MARKER)
    require(out_marker == marker_pos and output.find(MARKER, out_marker + 1) < 0,
            "Output marker location/uniqueness failed")
    out_indexed = output[out_marker + 8:]
    out_max, out_count = struct.unpack_from(">HH", out_indexed, 0)
    require((out_max, out_count) == (max_index_size, EXPECTED_FRAGMENTS),
            "Output indexed header failed")
    out_fragments = decode_fragments(out_indexed, out_count)
    out_count_pos = 4 + out_count * 4
    out_tables = struct.unpack_from(">H", out_indexed, out_count_pos)[0]
    require(out_tables == 5, f"Output table count is not five: {out_tables}")
    out_desc_pos = out_count_pos + 2
    verified = set()
    decoded_count = 0
    for output_index in range(out_tables):
        first_id, text_offset, entries_offset = struct.unpack_from(
            ">III", out_indexed, out_desc_pos + output_index * 12
        )
        decoded = decode_table(
            out_indexed, first_id, text_offset, entries_offset,
            out_max, out_max * 255, out_fragments
        )
        expected = encoded_tables[output_index]
        require(len(decoded) == len(expected["rows"]),
                f"Decoded row count mismatch in output table {output_index}")
        for decoded_row, expected_row in zip(decoded, expected["rows"]):
            sid = int(expected_row["string_id"])
            key = (expected["source_table"], sid)
            require(decoded_row["string_id"] == sid,
                    f"Decoded String ID mismatch at output table {output_index}: {sid}")
            require(decoded_row["text"] == arabic_rows[key],
                    f"Arabic text roundtrip mismatch at source key {key}")
            require(key not in verified, f"Duplicate decoded Arabic key: {key}")
            verified.add(key)
            decoded_count += 1
    require(verified == set(arabic_rows), "Decoded Arabic key set differs from CSV")
    require(decoded_count == EXPECTED_ROWS, f"Decoded row count mismatch: {decoded_count}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(output)
    report = {
        "status": "ARABIC_FIVE_TABLE_ROUNDTRIP_PASSED",
        "source_sha256": EXPECTED_SOURCE_SHA,
        "output_sha256": sha(output),
        "source_bytes": len(source),
        "output_bytes": len(output),
        "arabic_rows": decoded_count,
        "fragment_count": EXPECTED_FRAGMENTS,
        "table_count": table_count,
        "tables": table_reports,
        "opaque_tail_bytes_preserved": OPAQUE_TAIL_BYTES,
        "prefix_preserved_except_known_embedded_length": True,
        "independent_decoder_roundtrip": True,
        "forge_modified": False,
        "limitations": [
            "Candidate package only; no Forge archive replacement was performed.",
            "Five-table structural acceptance by the game runtime is not yet proven.",
            "Arabic shaping, BiDi behavior, and font glyph coverage are not proven by byte-level roundtrip.",
            "The embedded length field update follows the audited French package framing hypothesis.",
        ],
        "output_path": str(OUT),
        "report_path": str(REPORT),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", report["status"])
    print("Arabic rows independently decoded:", decoded_count)
    print("Fragments:", EXPECTED_FRAGMENTS, "| tables:", table_count)
    for item in table_reports:
        print("TABLE", item["output_table"], "source", item["source_table"],
              "| rows", item["rows"], "| text bytes", item["text_bytes"],
              "| IDs", item["first_id"], "->", item["last_id"])
    print("Source/output bytes:", len(source), "/", len(output))
    print("Output SHA-256:", report["output_sha256"])
    print("Candidate:", OUT)
    print("Report:", REPORT)
    print("French baseline and Forge were not modified.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BuildError, KeyError, TypeError, ValueError, OSError, struct.error, DecodeError) as exc:
        raise SystemExit(f"FIVE-TABLE WRITER FAILED: {exc}")
