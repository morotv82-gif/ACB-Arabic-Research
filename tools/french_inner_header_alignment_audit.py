#!/usr/bin/env python3
"""Read-only audit of the alternate 33-byte pre-marker header alignment.

The earlier probe treated offset +8 as the class hash. Its own decoded values
show that the known LocalizationPackage class hash (0x6E3C9C6F) instead occurs
at +13, exactly after an 8-byte ID, a 4-byte still-unknown field, and a
1-byte flag. This audit tests that alternate field alignment without naming
the unknown field or modifying any input.
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
OUT = ROOT / "extracted" / "french_inner_header_alignment_audit.json"
EXPECTED_SHA256 = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"
MARKER = bytes.fromhex("b58983d2")
KNOWN_CLASS_HASH = 0x6E3C9C6F
PRE_MARKER_BYTES = 33


class AuditError(Exception):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AuditError(message)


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
    start = marker_pos - PRE_MARKER_BYTES
    require(start >= 0, "Candidate header starts before payload")
    header = payload[start:marker_pos]
    require(len(header) == PRE_MARKER_BYTES, "Candidate pre-marker header is truncated")

    package_id = struct.unpack_from("<Q", header, 0)[0]
    unknown_u32_raw = header[8:12]
    unknown_u32 = struct.unpack("<I", unknown_u32_raw)[0]
    flag = header[12]
    class_hash_raw = header[13:17]
    class_hash = struct.unpack("<I", class_hash_raw)[0]
    language = struct.unpack_from("<I", header, 17)[0]
    reserved = header[21:33]

    marker_and_length = payload[marker_pos:marker_pos + 8]
    require(len(marker_and_length) == 8, "Marker/length field is truncated")
    require(marker_and_length[:4] == MARKER, "Marker mismatch")
    length_raw = marker_and_length[4:8]
    length_le = struct.unpack("<I", length_raw)[0]
    indexed_start = marker_pos + 8
    physical = payload[indexed_start:]
    require(length_le <= len(physical), "Declared length exceeds physical indexed data")
    tail = physical[length_le:]

    report = {
        "status": "ALTERNATE_INNER_HEADER_ALIGNMENT_MATCH",
        "read_only": True,
        "payload_bytes": len(payload),
        "payload_sha256": sha(payload),
        "marker_offset": marker_pos,
        "candidate_header_start": start,
        "pre_marker_header_bytes": len(header),
        "package_id_u64_le": package_id,
        "unknown_u32_offset": start + 8,
        "unknown_u32_raw_hex": unknown_u32_raw.hex(),
        "unknown_u32_le": f"0x{unknown_u32:08X}",
        "flag_offset": start + 12,
        "flag_u8": flag,
        "class_hash_offset": start + 13,
        "class_hash_raw_hex": class_hash_raw.hex(),
        "class_hash_u32_le": f"0x{class_hash:08X}",
        "expected_localization_package_class_hash": f"0x{KNOWN_CLASS_HASH:08X}",
        "class_hash_matches": class_hash == KNOWN_CLASS_HASH,
        "language_offset": start + 17,
        "language_u32_le": language,
        "reserved_12_bytes_hex": reserved.hex(),
        "marker_hex": MARKER.hex(),
        "length_field_raw_hex": length_raw.hex(),
        "length_u32_le": length_le,
        "indexed_physical_bytes": len(physical),
        "declared_indexed_bytes": length_le,
        "trailing_bytes": len(tail),
        "trailing_hex": tail.hex(),
        "candidate_layout": [
            {"offset": start, "length": 8, "field": "package_id_candidate"},
            {"offset": start + 8, "length": 4, "field": "unknown_u32_preserve"},
            {"offset": start + 12, "length": 1, "field": "flag_candidate"},
            {"offset": start + 13, "length": 4, "field": "LocalizationPackage_class_hash"},
            {"offset": start + 17, "length": 4, "field": "language_candidate"},
            {"offset": start + 21, "length": 12, "field": "reserved_or_unknown_preserve"},
        ],
        "interpretation_limits": [
            "The 33-byte alignment is consistent with the related LocalizationPackage header size.",
            "The class hash at +13 matches 0x6E3C9C6F; the earlier +8 interpretation was incorrect.",
            "The 4-byte field at +8 remains unknown and is not assigned semantics.",
            "Flag, language, and reserved-field semantics are not independently confirmed for Brotherhood.",
            "The 16-byte tail remains unexplained and must be preserved.",
            "No resource bytes, Forge files, CSV files, or game files are modified.",
        ],
    }
    require(class_hash == KNOWN_CLASS_HASH,
            f"Alternate class-hash alignment mismatch: 0x{class_hash:08X}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", report["status"])
    print("Candidate header:", start, "..", marker_pos, f"({len(header)} bytes)")
    print("Package ID:", package_id)
    print("Unknown u32 at +8:", report["unknown_u32_le"], "| raw:", unknown_u32_raw.hex())
    print("Flag at +12:", flag)
    print("Class hash at +13:", report["class_hash_u32_le"], "| MATCH:", class_hash == KNOWN_CLASS_HASH)
    print("Language candidate at +17:", language)
    print("Reserved 12 bytes:", reserved.hex())
    print("Length LE:", length_le, "| physical indexed:", len(physical), "| trailing:", len(tail))
    print("Trailing hex:", tail.hex())
    print("Report:", OUT)
    print("Read-only alternate header alignment audit complete.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AuditError, OSError, struct.error) as exc:
        raise SystemExit(f"INNER HEADER ALIGNMENT AUDIT FAILED: {exc}")
