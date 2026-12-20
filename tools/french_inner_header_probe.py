#!/usr/bin/env python3
"""Read-only probe of the candidate inner LocalizationPackage header.

The known marker is at payload offset 156. A reference LocalizationPackage
layout places 33 bytes before the marker (ID/class/flag/type/language/reserved),
so this probe examines the candidate header beginning at offset 123. It does
not assume the reference class hash or undocumented prefix semantics.
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
OUT = ROOT / "extracted" / "french_inner_header_probe.json"
EXPECTED_SHA256 = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"
MARKER = bytes.fromhex("b58983d2")
REFERENCE_CLASS_HASH = 0x6E3C9C6F
PRE_MARKER_HEADER_BYTES = 33


class ProbeError(Exception):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ProbeError(message)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def main() -> int:
    require(SOURCE.is_file(), f"French payload missing: {SOURCE}")
    payload = SOURCE.read_bytes()
    require(len(payload) == 140554, "Unexpected French payload size")
    require(sha(payload) == EXPECTED_SHA256, "French baseline SHA-256 mismatch")

    marker_pos = payload.find(MARKER)
    require(marker_pos >= 0 and payload.find(MARKER, marker_pos + 1) < 0,
            "Marker missing or ambiguous")
    candidate_start = marker_pos - PRE_MARKER_HEADER_BYTES
    require(candidate_start >= 0, "Candidate inner-header start is negative")
    require(candidate_start + 41 <= len(payload), "Candidate inner header is truncated")

    raw = payload[candidate_start:marker_pos + 8]
    require(len(raw) == 41, "Candidate header is not 41 bytes")

    package_id = struct.unpack_from("<Q", raw, 0)[0]
    class_hash = struct.unpack_from("<I", raw, 8)[0]
    flag = raw[12]
    package_type = struct.unpack_from("<i", raw, 13)[0]
    language = struct.unpack_from("<I", raw, 17)[0]
    reserved = raw[21:33]
    marker = raw[33:37]
    length_raw = raw[37:41]
    length_le = struct.unpack("<i", length_raw)[0]
    length_be = struct.unpack(">i", length_raw)[0]

    indexed_start = candidate_start + 41
    indexed_physical = payload[indexed_start:]
    require(length_le >= 0, "Candidate little-endian length is negative")
    require(length_le <= len(indexed_physical), "Candidate length exceeds remaining payload")
    declared = indexed_physical[:length_le]
    trailing = indexed_physical[length_le:]

    report = {
        "status": "FRENCH_INNER_HEADER_PROBED",
        "read_only": True,
        "payload_bytes": len(payload),
        "payload_sha256": sha(payload),
        "marker_offset": marker_pos,
        "candidate_inner_header_start": candidate_start,
        "candidate_inner_header_bytes": len(raw),
        "candidate_inner_header_hex": raw.hex(),
        "package_id_u64_little_endian": package_id,
        "class_hash_u32_little_endian": f"0x{class_hash:08X}",
        "reference_localization_package_class_hash": f"0x{REFERENCE_CLASS_HASH:08X}",
        "class_hash_matches_reference": class_hash == REFERENCE_CLASS_HASH,
        "flag_u8": flag,
        "type_i32_little_endian": package_type,
        "language_u32_little_endian": language,
        "reserved_12_bytes_hex": reserved.hex(),
        "marker_hex": marker.hex(),
        "length_field_raw_hex": length_raw.hex(),
        "length_i32_little_endian": length_le,
        "length_i32_big_endian": length_be,
        "indexed_data_start_in_payload": indexed_start,
        "indexed_data_physical_bytes": len(indexed_physical),
        "declared_indexed_bytes": len(declared),
        "bytes_after_declared_length": len(trailing),
        "trailing_bytes_hex": trailing.hex(),
        "leading_opaque_prefix_before_candidate_header": {
            "start": 0,
            "end_exclusive": candidate_start,
            "length": candidate_start,
            "sha256": sha(payload[:candidate_start]),
            "hex": payload[:candidate_start].hex(),
        },
        "reference_layout_comparison": {
            "reference_pre_marker_header_bytes": PRE_MARKER_HEADER_BYTES,
            "reference_class_hash_match": class_hash == REFERENCE_CLASS_HASH,
            "reference_reader_would_have_trailing_bytes_if_given_this_whole_payload": len(trailing) > 0,
        },
        "interpretation_limits": [
            "Offset 123 is a candidate inferred from marker offset 156 minus the 33-byte pre-marker layout; it is not independently proven to be the true object boundary.",
            "The class hash is compared with a related-game reference implementation, not assumed to be authoritative for Brotherhood.",
            "No semantics are assigned to the leading prefix, reserved bytes, or trailing bytes.",
            "No input file or game resource is modified.",
        ],
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", report["status"])
    print("Marker offset:", marker_pos, "| candidate inner-header start:", candidate_start)
    print("Candidate package ID:", package_id)
    print("Candidate class hash:", report["class_hash_u32_little_endian"],
          "| matches reference:", report["class_hash_matches_reference"])
    print("Flag/type/language:", flag, "/", package_type, "/", language)
    print("Reserved bytes:", reserved.hex())
    print("Length field:", length_raw.hex(), "| LE:", length_le, "| BE:", length_be)
    print("Physical indexed bytes:", len(indexed_physical),
          "| declared:", len(declared), "| trailing:", len(trailing))
    print("Trailing hex:", trailing.hex())
    print("Leading prefix bytes:", candidate_start)
    print("Report:", OUT)
    print("Read-only candidate header probe complete; no unknown bytes reinterpreted.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ProbeError, OSError, struct.error) as exc:
        raise SystemExit(f"INNER HEADER PROBE FAILED: {exc}")
