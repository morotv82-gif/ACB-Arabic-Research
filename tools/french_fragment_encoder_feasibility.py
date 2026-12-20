#!/usr/bin/env python3
"""French-only fragment-reference audit and inverse index-code feasibility test.

Reads the corrected French Subtitles BIN and its French CSV only. It decodes
existing entry token streams, inventories fragment graph/codepoint coverage,
and tests a derived inverse encoder for every reference observed in the
original streams. It does not create fragments or rewrite any package.
"""
from __future__ import annotations
import csv
import hashlib
import json
import struct
from collections import Counter
from pathlib import Path

from french_decode_validation import MARKER, DecodeError, decode_fragments

ROOT = Path.home() / "ACB_AR_WORK"
BIN = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
CSV = ROOT / "extracted" / "LocalizationPackage_French_Subtitles.csv"
OUT = ROOT / "extracted" / "french_fragment_encoder_feasibility.json"
EXPECTED_SHA = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def load_csv() -> dict[tuple[int, int], str]:
    result = {}
    with CSV.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not {"table", "string_id", "text"}.issubset(reader.fieldnames or []):
            raise SystemExit("French CSV schema mismatch")
        for line, row in enumerate(reader, 2):
            key = (int(row["table"]), int(row["string_id"]))
            if key in result:
                raise SystemExit(f"Duplicate French CSV key at line {line}")
            result[key] = row.get("text") or ""
    return result


def encode_ref(fragment_index: int, max_index_size: int) -> bytes:
    """Inverse of the observed reference decoder for a zero-based fragment index."""
    code = fragment_index - 1
    if code < 0:
        raise ValueError("Fragment zero is not addressable by text token encoding")
    mask = max_index_size * 255
    if code < max_index_size:
        return bytes((code,))
    wide = code + mask
    if wide <= 0xFEFF:
        return struct.pack(">H", wide)
    if code <= 0x7FFF:
        return b"\xff" + struct.pack(">h", code)
    raise ValueError(f"Fragment index {fragment_index} exceeds encodable range")


def decode_ref(data: bytes, pos: int, max_index_size: int) -> tuple[int, int]:
    first = data[pos]
    pos += 1
    if first < max_index_size:
        code = first
    elif first == 0xFF:
        code = struct.unpack_from(">h", data, pos)[0]
        pos += 2
    else:
        second = data[pos]
        pos += 1
        code = ((first << 8) | second) - (max_index_size * 255)
    return code + 1, pos


def main() -> int:
    for p in (BIN, CSV):
        if not p.is_file():
            raise SystemExit(f"Required French-only input missing: {p}")
    package = BIN.read_bytes()
    if len(package) != 140554 or sha(package) != EXPECTED_SHA:
        raise SystemExit("French baseline size/SHA mismatch")
    marker = package.find(MARKER)
    if marker < 0 or package.find(MARKER, marker + 1) >= 0:
        raise SystemExit("French indexed marker missing/ambiguous")
    data = package[marker + 8:]
    max_index_size, fragment_count = struct.unpack_from(">HH", data, 0)
    mask = max_index_size * 255
    fragments = decode_fragments(data, fragment_count)
    table_count_pos = 4 + fragment_count * 4
    table_count = struct.unpack_from(">H", data, table_count_pos)[0]
    desc_start = table_count_pos + 2
    csv_rows = load_csv()

    fragment_records = [
        struct.unpack_from(">HH", data, 4 + i * 4)
        for i in range(fragment_count)
    ]
    leaf_codepoints = []
    composite_count = 0
    empty_count = 0
    graph_edges = 0
    for i, (right, left) in enumerate(fragment_records):
        if left == 0 and right == 0:
            empty_count += 1
        elif left == 0:
            leaf_codepoints.append(right)
        else:
            composite_count += 1
            graph_edges += 2
            if left >= fragment_count or right >= fragment_count:
                raise SystemExit(f"Fragment {i} has out-of-range child reference")

    leaf_counter = Counter(leaf_codepoints)
    text_to_fragment = {}
    duplicate_fragment_texts = 0
    for i, text in enumerate(fragments):
        if text in text_to_fragment:
            duplicate_fragment_texts += 1
        else:
            text_to_fragment[text] = i

    ref_counter = Counter()
    token_count = 0
    byte_form_counts = Counter()
    rows_verified = 0
    table_summaries = []
    all_refs_roundtrip = True
    max_ref = -1
    errors = []
    for ti in range(table_count):
        first_id, text_offset, entries_offset = struct.unpack_from(">III", data, desc_start + ti * 12)
        additional, first_end = struct.unpack_from(">HH", data, entries_offset)
        ids = [first_id]
        ends = [first_end]
        p = entries_offset + 4
        for _ in range(additional):
            id_offset, end_offset = struct.unpack_from(">HH", data, p)
            p += 4
            ids.append(first_id + id_offset)
            ends.append(end_offset)
        consumed = 0
        cursor = text_offset
        table_tokens = 0
        for sid, end in zip(ids, ends):
            pieces = []
            while consumed < end:
                start = cursor
                ref, cursor = decode_ref(data, cursor, max_index_size)
                consumed += cursor - start
                if ref < 0 or ref >= fragment_count:
                    raise SystemExit(f"String ID {sid}: decoded fragment reference out of range: {ref}")
                pieces.append(fragments[ref])
                ref_counter[ref] += 1
                token_count += 1
                table_tokens += 1
                max_ref = max(max_ref, ref)
                form = "one_byte" if cursor - start == 1 else ("two_byte_wide" if data[start] != 0xFF else "ff_signed16")
                byte_form_counts[form] += 1
                try:
                    encoded = encode_ref(ref, max_index_size)
                    decoded_ref, endpos = decode_ref(encoded, 0, max_index_size)
                    if decoded_ref != ref or endpos != len(encoded) or encoded != data[start:cursor]:
                        all_refs_roundtrip = False
                        errors.append({"table":ti,"string_id":sid,"fragment":ref,"original":data[start:cursor].hex(),"reencoded":encoded.hex()})
                except ValueError as exc:
                    all_refs_roundtrip = False
                    errors.append({"table":ti,"string_id":sid,"fragment":ref,"error":str(exc)})
            actual = "".join(pieces)
            expected = csv_rows.get((ti, sid))
            if actual != expected:
                raise SystemExit(f"French text mismatch at table={ti}, StringID={sid}")
            rows_verified += 1
        table_summaries.append({"table":ti,"rows":len(ids),"token_references":table_tokens})

    if rows_verified != len(csv_rows):
        raise SystemExit(f"Decoded rows {rows_verified} != French CSV rows {len(csv_rows)}")

    unique_leaf = sorted(set(leaf_codepoints))
    non_bmp = [cp for cp in unique_leaf if cp > 0xFFFF]
    result = {
        "status":"FRENCH_FRAGMENT_ENCODER_FEASIBILITY_COMPLETE",
        "source_bytes":len(package),
        "source_sha256":sha(package),
        "max_index_size":max_index_size,
        "index_mask":mask,
        "fragment_count":fragment_count,
        "fragment_types":{
            "leaf_codepoint_records":len(leaf_codepoints),
            "unique_leaf_codepoints":len(unique_leaf),
            "composite_records":composite_count,
            "empty_records":empty_count,
            "composite_child_edges":graph_edges,
            "duplicate_decoded_fragment_strings":duplicate_fragment_texts,
        },
        "leaf_codepoints":{
            "unique_values":unique_leaf,
            "unicode_characters":"".join(chr(cp) for cp in unique_leaf if 0 <= cp <= 0x10FFFF),
            "non_bmp_values":non_bmp,
        },
        "text_reference_encoding":{
            "token_references":token_count,
            "unique_referenced_fragments":len(ref_counter),
            "max_referenced_fragment_index":max_ref,
            "reference_form_counts":dict(byte_form_counts),
            "all_observed_references_inverse_roundtrip":all_refs_roundtrip,
            "inverse_roundtrip_error_count":len(errors),
            "inverse_roundtrip_error_examples":errors[:20],
        },
        "table_summaries":table_summaries,
        "french_rows_verified":rows_verified,
        "all_french_text_matches_csv":True,
        "limitations":[
            "French Subtitles BIN and French CSV only; no other language source is read.",
            "The inverse index encoding is validated only against references observed in the original French text streams.",
            "No new fragments are created; no Arabic codepoint or composite-fragment encoding is tested.",
            "No entry directory, descriptor, fragment table, encoded text, or package byte is written or modified.",
            "This is feasibility evidence, not a changed-text serializer or in-game test.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:",result["status"])
    print("max_index_size:",max_index_size,"| mask:",mask,"| fragments:",fragment_count)
    print("Fragment records: leaves=",len(leaf_codepoints),"unique codepoints=",len(unique_leaf),
          "| composites=",composite_count,"| empty=",empty_count)
    print("Text references:",token_count,"| unique referenced fragments:",len(ref_counter),
          "| max reference:",max_ref)
    print("Reference forms:",dict(byte_form_counts))
    print("ALL OBSERVED REFERENCES INVERSE-ROUNDTRIP:",all_refs_roundtrip)
    print("French rows verified:",rows_verified,"| all text matches CSV: True")
    print("Report:",OUT)
    print("Read-only French fragment encoder feasibility audit complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
