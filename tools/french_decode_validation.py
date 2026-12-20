#!/usr/bin/env python3
"""Read-only French subtitle fragment decoder and CSV comparison.

Uses only the French subtitle package and its extracted CSV. It follows the
reference LocalizationPackage fragment/table decoding algorithm. It does not
modify source files, repair entries, or serialize a package.
"""
from __future__ import annotations

import csv
import json
import struct
import sys
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
BIN_PATH = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
CSV_PATH = ROOT / "extracted" / "LocalizationPackage_French_Subtitles.csv"
OUT_PATH = ROOT / "extracted" / "french_decode_validation.json"
MARKER = bytes.fromhex("b5 89 83 d2")


class DecodeError(Exception):
    pass


def decode_fragments(data: bytes, fragment_count: int) -> list[str]:
    fragments = [
        struct.unpack_from(">HH", data, 4 + i * 4)
        for i in range(fragment_count)
    ]
    decoded: list[str | None] = [None] * fragment_count
    visiting = [False] * fragment_count
    sys.setrecursionlimit(max(10000, fragment_count * 3))

    def visit(index: int) -> str:
        if index < 0 or index >= fragment_count:
            raise DecodeError(f"Fragment reference out of range: {index}")
        if decoded[index] is not None:
            return decoded[index] or ""
        if visiting[index]:
            raise DecodeError(f"Fragment cycle at index {index}")

        visiting[index] = True
        right, left = fragments[index]

        if left == 0 and right == 0:
            value = ""
        elif left == 0:
            try:
                value = chr(right)
            except ValueError as exc:
                raise DecodeError(f"Invalid Unicode code point: {right}") from exc
        else:
            if left >= fragment_count or right >= fragment_count:
                raise DecodeError(
                    f"Fragment {index} points outside table: left={left}, right={right}"
                )
            value = visit(left) + visit(right)

        visiting[index] = False
        decoded[index] = value
        return value

    return [visit(i) for i in range(fragment_count)]


def decode_table(
    data: bytes,
    first_id: int,
    text_offset: int,
    entries_offset: int,
    max_index_size: int,
    index_mask: int,
    fragments: list[str],
) -> list[dict]:
    if entries_offset + 4 > len(data):
        raise DecodeError("Entry header outside indexed data")

    additional_count, first_end = struct.unpack_from(">HH", data, entries_offset)
    records_end = entries_offset + 4 + additional_count * 4
    if records_end > len(data):
        raise DecodeError("Entry directory outside indexed data")

    ids = [first_id]
    ends = [first_end]
    cursor = entries_offset + 4

    for _ in range(additional_count):
        id_offset, end_offset = struct.unpack_from(">HH", data, cursor)
        cursor += 4
        ids.append(first_id + id_offset)
        ends.append(end_offset)

    if text_offset > len(data):
        raise DecodeError("Text offset outside indexed data")

    text_cursor = text_offset
    consumed = 0
    results = []

    for record_index, (string_id, end_offset) in enumerate(zip(ids, ends)):
        if end_offset < consumed:
            raise DecodeError(
                f"Non-monotonic end offset at record {record_index}: "
                f"{end_offset} < {consumed}"
            )

        pieces = []
        while consumed < end_offset:
            if text_cursor >= len(data):
                raise DecodeError("Unexpected end of indexed data while decoding text")

            first = data[text_cursor]
            text_cursor += 1
            consumed += 1

            if first < max_index_size:
                fragment_index = first
            elif first == 0xFF:
                if text_cursor + 2 > len(data):
                    raise DecodeError("Truncated long fragment index")
                fragment_index = struct.unpack_from(">h", data, text_cursor)[0]
                text_cursor += 2
                consumed += 2
            else:
                if text_cursor >= len(data):
                    raise DecodeError("Truncated wide fragment index")
                second = data[text_cursor]
                text_cursor += 1
                consumed += 1
                fragment_index = ((first << 8) | second) - index_mask

            fragment_index += 1
            if fragment_index < 0 or fragment_index >= len(fragments):
                raise DecodeError(
                    f"Decoded fragment index out of range at String ID {string_id}: "
                    f"{fragment_index}"
                )
            pieces.append(fragments[fragment_index])

        # Match the reference reader: it stops when consumed >= EndOffset.
        # A multi-byte fragment code can cross the boundary; rejecting that
        # overshoot would be stricter than the reference format implementation.
        results.append({
            "string_id": string_id,
            "text": "".join(pieces),
            "encoded_start": ends[record_index - 1] if record_index else 0,
            "encoded_end": end_offset,
            "consumed_end": consumed,
            "boundary_overshoot": consumed - end_offset,
        })

    return results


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
        required = {"table", "string_id", "text"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise SystemExit(f"CSV columns mismatch: {reader.fieldnames}")
        for line_no, row in enumerate(reader, start=2):
            try:
                key = (int(row["table"]), int(row["string_id"]))
            except (TypeError, ValueError):
                raise SystemExit(f"Invalid CSV table/ID at line {line_no}")
            if key in csv_rows:
                raise SystemExit(f"Duplicate CSV key: {key}")
            csv_rows[key] = row.get("text") or ""

    try:
        fragments = decode_fragments(data, fragment_count)
        index_mask = max_index_size * 255
        decoded_rows = []
        table_summaries = []

        for table_index, (first_id, text_offset, entries_offset) in enumerate(descriptors):
            rows = decode_table(
                data, first_id, text_offset, entries_offset,
                max_index_size, index_mask, fragments
            )
            decoded_rows.extend((table_index, row) for row in rows)

            mismatches = []
            for row in rows:
                key = (table_index, row["string_id"])
                csv_text = csv_rows.get(key)
                if csv_text is None:
                    mismatches.append({
                        "string_id": row["string_id"],
                        "kind": "missing_csv_row",
                        "decoded_sample": row["text"][:180],
                    })
                elif csv_text != row["text"]:
                    mismatches.append({
                        "string_id": row["string_id"],
                        "kind": "text_mismatch",
                        "decoded_length": len(row["text"]),
                        "csv_length": len(csv_text),
                        "decoded_sample": row["text"][:180],
                        "csv_sample": csv_text[:180],
                    })

            table_summaries.append({
                "table": table_index,
                "decoded_rows": len(rows),
                "records_with_boundary_overshoot": sum(
                    row["boundary_overshoot"] > 0 for row in rows
                ),
                "maximum_boundary_overshoot": max(
                    (row["boundary_overshoot"] for row in rows), default=0
                ),
                "matching_rows": len(rows) - len(mismatches),
                "mismatch_count": len(mismatches),
                "mismatch_examples": mismatches[:20],
                "all_text_matches_csv": not mismatches,
            })

    except (DecodeError, struct.error, IndexError) as exc:
        report = {
            "status": "DECODE_ERROR",
            "error": str(exc),
            "source_package": BIN_PATH.name,
            "source_csv": CSV_PATH.name,
            "limitations": [
                "French subtitle inputs only.",
                "Read-only; no source file was modified.",
                "A decode error does not by itself prove source corruption.",
            ],
        }
        OUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("STATUS: DECODE_ERROR")
        print("ERROR:", exc)
        print("Report:", OUT_PATH)
        return 2

    decoded_keys = {(table, row["string_id"]) for table, row in decoded_rows}
    csv_only = sorted(set(csv_rows) - decoded_keys)
    report = {
        "status": "COMPARED",
        "source_package": BIN_PATH.name,
        "source_csv": CSV_PATH.name,
        "indexed_data_bytes": len(data),
        "max_index_size": max_index_size,
        "fragment_count": fragment_count,
        "table_count": table_count,
        "decoded_rows": len(decoded_rows),
        "csv_rows": len(csv_rows),
        "csv_only_keys_count": len(csv_only),
        "csv_only_keys_examples": csv_only[:20],
        "tables": table_summaries,
        "all_decoded_text_matches_csv": (
            not csv_only and all(t["all_text_matches_csv"] for t in table_summaries)
        ),
        "limitations": [
            "French subtitle package and French subtitle CSV only.",
            "Decoder follows the referenced LocalizationPackage fragment and table algorithm, including stopping at or beyond each EndOffset.",
            "A multi-byte code may cross an EndOffset; this is reported diagnostically rather than rejected.",
            "Exact agreement validates decoded text against this CSV, not in-game rendering.",
            "No package or CSV bytes are modified; no serialization is performed.",
        ],
    }

    OUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", report["status"])
    print("Decoded rows:", len(decoded_rows), "| CSV rows:", len(csv_rows))
    for table in table_summaries:
        print(
            f"Table {table['table']}: decoded={table['decoded_rows']} | "
            f"matches={table['matching_rows']} | "
            f"mismatches={table['mismatch_count']}"
        )
    print("CSV-only keys:", len(csv_only))
    print("ALL TEXT MATCH:", report["all_decoded_text_matches_csv"])
    print("Report:", OUT_PATH)
    print("Read-only French decode validation complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
