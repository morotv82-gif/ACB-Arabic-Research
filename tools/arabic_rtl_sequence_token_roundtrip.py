#!/usr/bin/env python3
"""Replace one disposable French subtitle entry with synthetic Arabic text.

Uses the already verified append-only payload as input, then replaces ONLY
the final entry of Table 0 in a new test output. All other French String IDs
and text must remain byte-for-byte/textually intact. The selected entry keeps
its original String ID; its old French text is recorded in the report.
No immutable source, CSV, Forge archive, or installed game file is modified.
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
APPENDED = ROOT / "roundtrip_tests" / "arabic_leaf_append_test.bin"
CAPACITY = ROOT / "extracted" / "arabic_fragment_capacity_audit.json"
CSV_PATH = ROOT / "extracted" / "LocalizationPackage_French_Subtitles.csv"
OUT = ROOT / "roundtrip_tests" / "arabic_rtl_sequence_test.bin"
REPORT = ROOT / "roundtrip_tests" / "arabic_rtl_sequence_test.json"
EXPECTED_SOURCE_SHA = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"
TAIL_BYTES = 16
TEST_TEXT = "السلام عليكم، ١٢٣"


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
            require(key not in rows, f"Duplicate French CSV key at line {line}")
            rows[key] = row.get("text") or ""
    return rows


def encode_ref(fragment_index: int, max_index_size: int) -> bytes:
    code = fragment_index - 1
    require(code >= 0, "Fragment index zero is reserved")
    mask = max_index_size * 255
    if code < max_index_size:
        return bytes((code,))
    wide = code + mask
    if wide <= 0xFEFF:
        return struct.pack(">H", wide)
    if code <= 0x7FFF:
        return b"\xff" + struct.pack(">h", code)
    raise TestError(f"Fragment index {fragment_index} exceeds token range")


def decode_one(data: bytes, pos: int, max_index_size: int) -> tuple[int, int]:
    require(pos < len(data), "Token starts beyond indexed data")
    first = data[pos]
    pos += 1
    if first < max_index_size:
        code = first
    elif first == 0xFF:
        require(pos + 2 <= len(data), "Truncated FF signed-16 token")
        code = struct.unpack_from(">h", data, pos)[0]
        pos += 2
    else:
        require(pos < len(data), "Truncated wide token")
        code = ((first << 8) | data[pos]) - max_index_size * 255
        pos += 1
    return code + 1, pos


def main() -> int:
    ap = argparse.ArgumentParser(description="Synthetic one-entry Arabic text roundtrip test.")
    ap.add_argument("--output", type=Path, default=OUT)
    args = ap.parse_args()
    output_path = args.output.expanduser().resolve()

    for p in (SOURCE, APPENDED, CAPACITY, CSV_PATH):
        require(p.is_file(), f"Required input missing: {p}")
    require(output_path != SOURCE.resolve() and output_path != APPENDED.resolve(),
            "Refusing to overwrite either immutable source or append-only test input")

    original = SOURCE.read_bytes()
    require(len(original) == 140554 and sha(original) == EXPECTED_SOURCE_SHA,
            "Immutable French source size/SHA mismatch")
    base = APPENDED.read_bytes()
    base_marker = base.find(MARKER)
    require(base_marker >= 0 and base.find(MARKER, base_marker + 1) < 0,
            "Append-only test marker missing or ambiguous")
    capacity = json.loads(CAPACITY.read_text(encoding="utf-8"))
    require(capacity.get("all_capacity_checks_pass") is True,
            "Arabic capacity audit did not pass")
    require(sha(original) == capacity.get("source_sha256"),
            "Capacity report does not match immutable French baseline")

    marker = base_marker
    indexed_start = marker + 8
    data = base[indexed_start:]
    max_index_size, fragment_count = struct.unpack_from(">HH", data, 0)
    require(fragment_count == 3200, f"Expected 3200 fragments, found {fragment_count}")
    old_fragment_count = int(capacity["existing_fragment_count"])
    plan = capacity["hypothetical_append_plan"]
    require(len(plan) == 89 and old_fragment_count == 3111,
            "Arabic append plan does not match expected audited repertoire")
    # Reuse an existing one-character fragment where available (notably space);
    # otherwise use the appended Arabic leaf index from the audited plan.
    original_fragments = decode_fragments(data, fragment_count)
    fragment_index_by_cp = {}
    for index, fragment in enumerate(original_fragments):
        if len(fragment) == 1:
            fragment_index_by_cp.setdefault(ord(fragment), index)
    appended_index_by_cp = {
        int(item["codepoint"]): int(item["fragment_index"]) for item in plan
    }

    # Encode a representative sequence with Arabic comma and Arabic-Indic digits.
    arabic_tokens = bytearray()
    for char in TEST_TEXT:
        cp = ord(char)
        ref = fragment_index_by_cp.get(cp, appended_index_by_cp.get(cp))
        require(ref is not None,
                f"No existing or appended single-character fragment for U+{cp:04X}")
        token = encode_ref(ref, max_index_size)
        decoded_ref, end = decode_one(token, 0, max_index_size)
        require(decoded_ref == ref and end == len(token),
                f"Arabic token inverse roundtrip failed for U+{cp:04X}")
        arabic_tokens.extend(token)

    # Parse all four original descriptors and select the last entry of Table 0.
    table_count_pos = 4 + fragment_count * 4
    table_count = struct.unpack_from(">H", data, table_count_pos)[0]
    require(table_count == 4, "Expected four original subtitle tables")
    desc_start = table_count_pos + 2
    descriptors = [
        struct.unpack_from(">III", data, desc_start + i * 12)
        for i in range(table_count)
    ]
    first_id, text_offset, entries_offset = descriptors[0]
    additional, first_end = struct.unpack_from(">HH", data, entries_offset)
    ids = [first_id]
    ends = [first_end]
    cursor = entries_offset + 4
    for _ in range(additional):
        id_offset, end_offset = struct.unpack_from(">HH", data, cursor)
        cursor += 4
        ids.append(first_id + id_offset)
        ends.append(end_offset)
    require(len(ids) == 18, f"Unexpected Table 0 row count: {len(ids)}")
    target_index = len(ids) - 1
    target_id = ids[target_index]
    target_start = ends[target_index - 1]
    target_end = ends[target_index]
    require(target_end >= target_start, "Target row has invalid byte boundaries")

    # Table 0's last entry must end exactly on its declared byte boundary.
    source_text_start = text_offset
    source_text_end = source_text_start + target_end
    require(source_text_end <= len(data) - TAIL_BYTES,
            "Table 0 text span exceeds indexed core")
    pos = source_text_start + target_start
    consumed = target_start
    old_pieces = []
    while consumed < target_end:
        ref, next_pos = decode_one(data, pos, max_index_size)
        consumed += next_pos - pos
        pos = next_pos
        require(ref < fragment_count, f"Original target token ref out of range: {ref}")
        old_pieces.append(decode_fragments(data, fragment_count)[ref])
    require(consumed == target_end,
            "Target French row ends with a token boundary overshoot; refusing ambiguous replacement")
    old_target_text = "".join(old_pieces)

    csv_rows = read_csv()
    require(csv_rows.get((0, target_id)) == old_target_text,
            "Target French row does not match French CSV")

    # Construct replacement stream and splice it into indexed data. All bytes
    # after the original Table 0 text end shift by delta; directory remains in
    # place, and only the final Table 0 EndOffset is patched.
    old_row_bytes = data[source_text_start + target_start:source_text_end]
    new_row_bytes = bytes(arabic_tokens)
    delta = len(new_row_bytes) - len(old_row_bytes)
    require(delta != 0, "Synthetic replacement unexpectedly has zero size delta")
    new_data = bytearray(data[:source_text_start + target_start] +
                         new_row_bytes +
                         data[source_text_end:])
    new_end = target_start + len(new_row_bytes)
    require(0 <= new_end <= 0xFFFF, "New Table 0 EndOffset exceeds UInt16")
    last_record_offset = entries_offset + 4 + (additional - 1) * 4
    struct.pack_into(">H", new_data, last_record_offset + 2, new_end)

    # Table 0 text offset and all directory offsets stay fixed. Later table
    # text offsets move by delta; their directories remain before text data.
    new_descriptors = []
    for ti, (fid, toff, eoff) in enumerate(descriptors):
        updated = (fid, toff if ti == 0 else toff + delta, eoff)
        struct.pack_into(">III", new_data, desc_start + ti * 12, *updated)
        new_descriptors.append(updated)

    # The resource's observed embedded length equals indexed bytes excluding
    # the final 16-byte opaque tail. Adjust only if the invariant still holds.
    old_embedded = struct.unpack_from("<I", base, marker + 4)[0]
    require(old_embedded == len(data) - TAIL_BYTES,
            "Embedded-length invariant mismatch; refusing framing update")
    new_embedded = old_embedded + delta
    package = bytearray(base[:indexed_start])
    struct.pack_into("<I", package, marker + 4, new_embedded)
    package.extend(new_data)
    output = bytes(package)

    # Parse and verify all rows. Exactly one key should now contain TEST_TEXT;
    # every other French row must remain identical to the CSV.
    out_marker = output.find(MARKER)
    out_data = output[out_marker + 8:]
    out_max, out_count = struct.unpack_from(">HH", out_data, 0)
    require((out_max, out_count) == (max_index_size, fragment_count),
            "Output fragment header changed unexpectedly")
    fragments = decode_fragments(out_data, out_count)
    for cp, ref in appended_index_by_cp.items():
        require(fragments[ref] == chr(cp),
                f"Appended leaf decode mismatch for U+{cp:04X}")

    out_table_count_pos = 4 + out_count * 4
    out_table_count = struct.unpack_from(">H", out_data, out_table_count_pos)[0]
    out_desc_start = out_table_count_pos + 2
    require(out_table_count == 4, "Output table count mismatch")
    seen = set()
    verified_french = 0
    verified_test = 0
    for ti in range(out_table_count):
        fid, toff, eoff = struct.unpack_from(">III", out_data, out_desc_start + ti * 12)
        require((fid, toff, eoff) == new_descriptors[ti],
                f"Descriptor mismatch in table {ti}")
        rows = decode_table(out_data, fid, toff, eoff,
                            out_max, out_max * 255, fragments)
        for row in rows:
            key = (ti, int(row["string_id"]))
            require(key not in seen, f"Duplicate output String ID: {key}")
            seen.add(key)
            if key == (0, target_id):
                require(row["text"] == TEST_TEXT,
                        "Synthetic Arabic text did not decode as expected")
                verified_test += 1
            else:
                require(key in csv_rows and row["text"] == csv_rows[key],
                        f"Untouched French text mismatch: {key}")
                verified_french += 1
    require(verified_test == 1, "Expected exactly one Arabic test entry")
    require(verified_french == 4924, f"Expected 4924 untouched French rows, got {verified_french}")
    require(seen == set(csv_rows), "String ID set changed")

    # Verify the final 16 opaque bytes and every original fragment record.
    require(out_data[-TAIL_BYTES:] == data[-TAIL_BYTES:],
            "Opaque indexed tail changed")
    require(out_data[4:4 + old_fragment_count * 4] ==
            data[4:4 + old_fragment_count * 4],
            "Original fragment records changed")
    require(len(output) == len(base) + delta,
            "Output package length does not match replacement delta")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    report_path = output_path.with_suffix(".json")
    output_path.write_bytes(output)
    report = {
        "status": "ARABIC_RTL_SEQUENCE_TOKEN_ROUNDTRIP_PASSED",
        "source_baseline_sha256": EXPECTED_SOURCE_SHA,
        "append_input_sha256": sha(base),
        "output_sha256": sha(output),
        "target_table": 0,
        "target_string_id": target_id,
        "original_french_text": old_target_text,
        "synthetic_arabic_text": TEST_TEXT,
        "arabic_codepoints": [ord(c) for c in TEST_TEXT],
        "uses_existing_fragments_when_available": True,
        "tests_arabic_comma_and_indic_digits": True,
        "arabic_token_bytes_hex": new_row_bytes.hex(),
        "old_row_encoded_bytes": len(old_row_bytes),
        "new_row_encoded_bytes": len(new_row_bytes),
        "package_size_delta": delta,
        "new_fragment_count": fragment_count,
        "verified_untouched_french_rows": verified_french,
        "verified_arabic_test_rows": verified_test,
        "all_string_ids_preserved": True,
        "opaque_tail_preserved": True,
        "original_fragment_records_preserved": True,
        "output_path": str(output_path),
        "limitations": [
            "Synthetic payload only; no Forge archive replacement or in-game test.",
            "One Table 0 entry is intentionally replaced; the immutable French CSV and source package remain unchanged.",
            "This validates token encoding and decoding of an Arabic sequence, space, Arabic comma, and Arabic-Indic digits, not visual RTL, shaping, glyph coverage, or BiDi.",
            "The test string is a technical probe, not a translation.",
            "Only French Subtitles package and French CSV are used as source data; no English localization is read."
        ]
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", report["status"])
    print("Target: Table 0 | String ID:", target_id)
    print("Original French text:", old_target_text)
    print("Synthetic Arabic text:", TEST_TEXT)
    print("Arabic token bytes:", new_row_bytes.hex())
    print("Package size delta:", delta)
    print("Untouched French rows verified:", verified_french, "| Arabic test rows:", verified_test)
    print("All String IDs preserved: True")
    print("Opaque tail preserved: True | original fragment records preserved: True")
    print("Output:", output_path)
    print("Report:", report_path)
    print("Arabic sequence token roundtrip complete; immutable inputs untouched.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (TestError, KeyError, TypeError, ValueError, struct.error) as exc:
        raise SystemExit(f"ARABIC SINGLE-STRING TEST FAILED: {exc}")
