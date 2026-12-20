#!/usr/bin/env python3
"""Read-only Arabic fragment-capacity audit against the French Subtitles format.

Reads only the immutable French Subtitles BIN and French CSV. It checks a
curated Arabic writing repertoire against the observed fragment record layout,
deduplicates characters already represented by single-character fragments,
and validates hypothetical appended fragment references using the inverse
token encoding. It does not append records or write a package.
"""
from __future__ import annotations
import csv
import hashlib
import json
import struct
from pathlib import Path

from french_decode_validation import MARKER, decode_fragments

ROOT = Path.home() / "ACB_AR_WORK"
BIN = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
CSV = ROOT / "extracted" / "LocalizationPackage_French_Subtitles.csv"
OUT = ROOT / "extracted" / "arabic_fragment_capacity_audit.json"
EXPECTED_SHA = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"

# Core Arabic script repertoire for Iraqi Arabic translation, plus common
# Arabic punctuation, Arabic-Indic digits, optional diacritics, tatweel,
# ZWJ/ZWNJ controls, and common Persian-derived letters used in regional names.
CORE = list(range(0x0621, 0x064B))
REGIONAL = [0x0671, 0x067E, 0x0686, 0x0698, 0x06A9, 0x06AF, 0x06CC]
DIACRITICS = list(range(0x064B, 0x0660))
PUNCTUATION = [0x060C, 0x061B, 0x061F, 0x066A, 0x066B, 0x066C, 0x06D4]
DIGITS = list(range(0x0660, 0x066A))
JOINING = [0x0640, 0x200C, 0x200D]
REQUIRED = sorted(set(CORE + REGIONAL + DIACRITICS + PUNCTUATION + DIGITS + JOINING))


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def encode_ref(ref: int, max_index_size: int) -> bytes:
    code = ref - 1
    if code < 0:
        raise ValueError("Fragment index zero is reserved/unaddressable")
    mask = max_index_size * 255
    if code < max_index_size:
        return bytes([code])
    wide = code + mask
    if wide <= 0xFEFF:
        return struct.pack(">H", wide)
    if code <= 0x7FFF:
        return b"\\xff" + struct.pack(">h", code)
    raise ValueError(f"Reference {ref} exceeds observed signed-16 token range")


def decode_ref(raw: bytes, max_index_size: int) -> int:
    first = raw[0]
    if first < max_index_size:
        code, consumed = first, 1
    elif first == 0xFF:
        if len(raw) != 3:
            raise ValueError("Bad FF signed-16 token length")
        code, consumed = struct.unpack(">h", raw[1:]), 3
        code = code[0]
    else:
        if len(raw) != 2:
            raise ValueError("Bad wide token length")
        code = ((first << 8) | raw[1]) - max_index_size * 255
        consumed = 2
    if consumed != len(raw):
        raise ValueError("Token length mismatch")
    return code + 1


def load_csv_rows() -> int:
    with CSV.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"table", "string_id", "text"}
        if not required.issubset(reader.fieldnames or []):
            raise SystemExit("French CSV schema mismatch")
        return sum(1 for _ in reader)


def main() -> int:
    for p in (BIN, CSV):
        if not p.is_file():
            raise SystemExit(f"Required French-only input missing: {p}")
    raw = BIN.read_bytes()
    if sha(raw) != EXPECTED_SHA or len(raw) != 140554:
        raise SystemExit("French Subtitles baseline size/SHA mismatch")
    marker = raw.find(MARKER)
    if marker < 0 or raw.find(MARKER, marker + 1) >= 0:
        raise SystemExit("French indexed marker missing or ambiguous")
    data = raw[marker + 8:]
    max_index_size, fragment_count = struct.unpack_from(">HH", data, 0)
    fragments = decode_fragments(data, fragment_count)
    records = [struct.unpack_from(">HH", data, 4 + i*4) for i in range(fragment_count)]
    csv_rows = load_csv_rows()

    existing_single = {}
    for index, value in enumerate(fragments):
        if len(value) == 1:
            existing_single.setdefault(ord(value), []).append(index)

    present = [cp for cp in REQUIRED if cp in existing_single]
    missing = [cp for cp in REQUIRED if cp not in existing_single]
    hypothetical = []
    next_index = fragment_count
    for cp in missing:
        hypothetical.append({
            "codepoint": cp,
            "character": chr(cp),
            "fragment_index": next_index,
            "record_right_u16": cp,
            "record_left_u16": 0,
        })
        next_index += 1

    new_count = fragment_count + len(hypothetical)
    max_token_ref = new_count - 1
    token_tests = []
    for item in hypothetical:
        token = encode_ref(item["fragment_index"], max_index_size)
        decoded = decode_ref(token, max_index_size)
        token_tests.append({
            "codepoint": item["codepoint"],
            "fragment_index": item["fragment_index"],
            "token_hex": token.hex(),
            "decoded_index": decoded,
            "roundtrip": decoded == item["fragment_index"],
            "token_bytes": len(token),
        })

    checks = {
        "all_required_codepoints_fit_u16": all(0 <= cp <= 0xFFFF for cp in REQUIRED),
        "all_new_leaf_records_fit_u16": all(0 <= x["record_right_u16"] <= 0xFFFF and x["record_left_u16"] == 0 for x in hypothetical),
        "new_fragment_count_fits_u16": new_count <= 0xFFFF,
        "all_hypothetical_refs_fit_observed_token_encoder": len(token_tests) == len(hypothetical) and all(x["roundtrip"] for x in token_tests),
        "all_hypothetical_refs_are_in_new_fragment_table": all(0 <= x["fragment_index"] < new_count for x in hypothetical),
        "reserved_zero_fragment_not_used_as_text_ref": all(x["fragment_index"] != 0 for x in hypothetical),
    }
    result = {
        "status": "ARABIC_FRAGMENT_CAPACITY_AUDIT_COMPLETE",
        "source_sha256": sha(raw),
        "source_bytes": len(raw),
        "french_csv_rows_present": csv_rows,
        "existing_fragment_count": fragment_count,
        "max_index_size": max_index_size,
        "required_repertoire": {
            "count": len(REQUIRED),
            "codepoints": REQUIRED,
            "characters": "".join(chr(cp) for cp in REQUIRED),
            "groups": {
                "core_arabic_letters": len(CORE),
                "regional_letters": len(REGIONAL),
                "diacritics": len(DIACRITICS),
                "punctuation": len(PUNCTUATION),
                "arabic_indic_digits": len(DIGITS),
                "joining_controls_and_tatweel": len(JOINING),
            },
        },
        "already_available_as_single_character_fragments": [
            {"codepoint": cp, "character": chr(cp), "fragment_indices": existing_single[cp]}
            for cp in present
        ],
        "missing_single_character_fragments": [
            {"codepoint": cp, "character": chr(cp)} for cp in missing
        ],
        "hypothetical_append_plan": hypothetical,
        "hypothetical_new_fragment_count": new_count,
        "highest_hypothetical_fragment_index": max_token_ref if hypothetical else None,
        "hypothetical_token_tests": token_tests,
        "checks": checks,
        "all_capacity_checks_pass": all(checks.values()),
        "limitations": [
            "This is a capacity and index-encoding feasibility check, not an Arabic fragment writer.",
            "It tests BMP Arabic codepoints as direct leaf records using the observed (codepoint, zero) record pattern.",
            "It does not prove that the game font contains Arabic glyphs or that Arabic shaping, bidirectional layout, or RTL are supported.",
            "It does not create composite fragments, append records, change text streams, or write a package.",
            "The repertoire is a practical initial set; translation review may identify additional symbols or characters.",
            "Only the French Subtitles BIN and French CSV are read; no English localization source is used.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", result["status"])
    print("Existing fragments:", fragment_count, "| required Arabic repertoire:", len(REQUIRED))
    print("Already present as single-character fragments:", len(present))
    print("New leaf records hypothetically required:", len(missing))
    print("Hypothetical fragment count:", fragment_count, "=>", new_count)
    print("Highest hypothetical index:", max_token_ref)
    print("All new leaf records fit UInt16:", checks["all_new_leaf_records_fit_u16"])
    print("All hypothetical references inverse-roundtrip:", checks["all_hypothetical_refs_fit_observed_token_encoder"])
    print("Fragment count fits UInt16:", checks["new_fragment_count_fits_u16"])
    print("ALL CAPACITY CHECKS PASS:", result["all_capacity_checks_pass"])
    print("Report:", OUT)
    print("Read-only Arabic fragment capacity audit complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
