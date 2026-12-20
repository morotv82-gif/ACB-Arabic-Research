#!/usr/bin/env python3
"""Read-only feasibility test for encoding French text with the existing fragments.

Reads only the French subtitle BIN and French subtitle CSV. It checks whether
every Unicode character can be represented by an existing one-character
fragment, then encodes and decodes each CSV string in memory. It does not
write a package, alter source files, or use another language package.
"""
from __future__ import annotations

import csv
import json
import struct
from collections import Counter, defaultdict
from pathlib import Path

from french_decode_validation import (
    MARKER,
    BIN_PATH,
    CSV_PATH,
    OUT_PATH as _DECODE_REPORT,
    DecodeError,
    decode_fragments,
    decode_table,
)

ROOT = Path.home() / "ACB_AR_WORK"
OUT_PATH = ROOT / "extracted" / "french_encoder_feasibility.json"


def encode_fragment(index: int, max_index_size: int, index_mask: int) -> bytes:
    """Encode fragment table index using the reference reader's index rules."""
    if index <= 0:
        raise ValueError("Fragment zero is the empty sentinel and cannot encode a character")
    code = index - 1
    if code < max_index_size:
        return bytes((code,))

    biased = code + index_mask
    if max_index_size <= biased <= 0xFEFF:
        return bytes((biased >> 8, biased & 0xFF))

    if 0 <= code <= 0x7FFF:
        return b"\xff" + struct.pack(">h", code)

    raise ValueError(
        f"Fragment index {index} cannot be represented by the reference index codes"
    )


def decode_encoded_text(
    encoded: bytes,
    max_index_size: int,
    index_mask: int,
    fragments: list[str],
) -> str:
    """Decode one in-memory encoded string using the reference index rules."""
    out = []
    pos = 0
    while pos < len(encoded):
        first = encoded[pos]
        pos += 1
        if first < max_index_size:
            code = first
        elif first == 0xFF:
            if pos + 2 > len(encoded):
                raise DecodeError("Truncated long fragment index in self-test")
            code = struct.unpack_from(">h", encoded, pos)[0]
            pos += 2
        else:
            if pos >= len(encoded):
                raise DecodeError("Truncated wide fragment index in self-test")
            code = ((first << 8) | encoded[pos]) - index_mask
            pos += 1

        fragment_index = code + 1
        if fragment_index < 0 or fragment_index >= len(fragments):
            raise DecodeError(
                f"Self-test fragment index outside table: {fragment_index}"
            )
        out.append(fragments[fragment_index])
    return "".join(out)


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
    if table_count == 0 or descriptor_end > len(data):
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

    fragments = decode_fragments(data, fragment_count)
    char_to_indices: dict[str, list[int]] = defaultdict(list)
    for index, fragment in enumerate(fragments):
        if index == 0 or len(fragment) != 1:
            continue
        codepoint = ord(fragment)
        if 0xD800 <= codepoint <= 0xDFFF:
            continue
        char_to_indices[fragment].append(index)

    all_chars = Counter()
    table_rows: dict[int, list[dict]] = defaultdict(list)
    decoded_count = 0
    for table_index, (first_id, text_offset, entries_offset) in enumerate(descriptors):
        rows = decode_table(
            data, first_id, text_offset, entries_offset,
            max_index_size, index_mask, fragments
        )
        for row in rows:
            key = (table_index, row["string_id"])
            if key not in csv_rows or csv_rows[key] != row["text"]:
                raise SystemExit(
                    f"French decoder/CSV mismatch at table {table_index}, "
                    f"String ID {row['string_id']}"
                )
            table_rows[table_index].append(row)
            all_chars.update(row["text"])
            decoded_count += 1

    csv_only = set(csv_rows) - {
        (table_index, row["string_id"])
        for table_index, rows in table_rows.items()
        for row in rows
    }
    if csv_only or decoded_count != len(csv_rows):
        raise SystemExit(
            f"French row coverage mismatch: decoded={decoded_count}, "
            f"CSV={len(csv_rows)}, CSV-only={len(csv_only)}"
        )

    encodable_indices: dict[str, list[int]] = {}
    for ch, indexes in char_to_indices.items():
        if ch not in all_chars:
            continue
        valid = []
        for index in indexes:
            try:
                encode_fragment(index, max_index_size, index_mask)
                valid.append(index)
            except ValueError:
                continue
        if valid:
            encodable_indices[ch] = valid

    missing = sorted(ch for ch in all_chars if ch not in encodable_indices)
    ambiguous = {
        ch: indexes for ch, indexes in char_to_indices.items()
        if ch in all_chars and len(indexes) > 1
    }

    chosen_index = {
        ch: min(
            indexes,
            key=lambda idx: (len(encode_fragment(idx, max_index_size, index_mask)), idx)
        )
        for ch, indexes in encodable_indices.items()
    }

    table_reports = []
    total_encoded_bytes = 0
    self_test_mismatches = 0
    for table_index, rows in table_rows.items():
        table_bytes = 0
        max_entry_bytes = 0
        max_id_delta = 0
        previous_encoded_ends = 0
        table_mismatches = 0

        for row in rows:
            text = row["text"]
            if any(ch not in chosen_index for ch in text):
                continue
            encoded = b"".join(
                encode_fragment(chosen_index[ch], max_index_size, index_mask)
                for ch in text
            )
            table_bytes += len(encoded)
            max_entry_bytes = max(max_entry_bytes, len(encoded))
            rebuilt = decode_encoded_text(
                encoded, max_index_size, index_mask, fragments
            )
            if rebuilt != text:
                self_test_mismatches += 1
                table_mismatches += 1

            current_end = previous_encoded_ends + len(encoded)
            if current_end > 0xFFFF:
                pass
            previous_encoded_ends = current_end
            max_id_delta = max(max_id_delta, row["string_id"] - rows[0]["string_id"])

        total_encoded_bytes += table_bytes
        table_reports.append({
            "table": table_index,
            "rows": len(rows),
            "character_encoded_bytes": table_bytes,
            "maximum_single_entry_bytes": max_entry_bytes,
            "maximum_id_delta": max_id_delta,
            "cumulative_end_offset_fits_uint16": previous_encoded_ends <= 0xFFFF,
            "self_test_mismatches": table_mismatches,
        })

    report = {
        "status": "CHARACTER_FRAGMENT_TESTED" if not missing and not self_test_mismatches else "CHARACTER_FRAGMENT_INCOMPLETE",
        "source_package": BIN_PATH.name,
        "source_csv": CSV_PATH.name,
        "decoded_rows_verified_against_csv": decoded_count,
        "max_index_size": max_index_size,
        "index_mask": index_mask,
        "fragment_count": fragment_count,
        "distinct_characters_in_french_text": len(all_chars),
        "characters_without_single_character_fragment_count": len(missing),
        "characters_without_single_character_fragment": [
            {"character": ch, "codepoint": f"U+{ord(ch):04X}", "frequency": all_chars[ch]}
            for ch in missing[:100]
        ],
        "characters_with_multiple_single_character_fragments": len(ambiguous),
        "ambiguous_character_examples": [
            {
                "character": ch,
                "codepoint": f"U+{ord(ch):04X}",
                "fragment_indexes": indexes[:20],
            }
            for ch, indexes in sorted(ambiguous.items(), key=lambda item: ord(item[0]))[:50]
        ],
        "character_encoded_bytes_total": total_encoded_bytes,
        "self_test_mismatches": self_test_mismatches,
        "tables": table_reports,
        "limitations": [
            "French subtitle package and French subtitle CSV only.",
            "This is an in-memory character-to-existing-fragment feasibility test.",
            "It does not serialize a package, rewrite offsets, or modify source files.",
            "A successful test does not prove that the game accepts rebuilt package data.",
            "Original composite fragments and table byte layout are not preserved by this character-level encoding experiment.",
            "No Arabic glyph, shaping, RTL, or BiDi support is tested.",
        ],
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("STATUS:", report["status"])
    print("Verified French rows:", decoded_count)
    print("Distinct French characters:", len(all_chars))
    print("Characters without one-character fragments:", len(missing))
    print("Character-encoding self-test mismatches:", self_test_mismatches)
    print("Encoded bytes by table:")
    for item in table_reports:
        print(
            f"  Table {item['table']}: rows={item['rows']} | "
            f"bytes={item['character_encoded_bytes']} | "
            f"max_entry={item['maximum_single_entry_bytes']} | "
            f"ID_delta_max={item['maximum_id_delta']} | "
            f"end_offsets_fit_uint16={item['cumulative_end_offset_fits_uint16']}"
        )
    print("Report:", OUT_PATH)
    print("Read-only French encoder feasibility test complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
