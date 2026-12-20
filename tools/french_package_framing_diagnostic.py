#!/usr/bin/env python3
"""Read-only French payload / Forge framing diagnostic.

Checks that the locally extracted French subtitle payload is the exact byte
range following the known 444-byte Forge resource header. Reports the embedded
indexed-data marker/length field and opaque tail without interpreting unknown
header fields or modifying any input.
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
FORGE = Path.home() / "storage/shared/Download/1DMP/General/Assassins-Creed-Brotherhood-apkvision/Assassins Creed Brotherhood/DataPC.forge"
OUT = ROOT / "extracted" / "french_package_framing_diagnostic.json"

RESOURCE_OFFSET = 43381208
RESOURCE_HEADER_BYTES = 444
FORGE_INDEX_LENGTH = 140558
EXPECTED_SOURCE_BYTES = 140554
EXPECTED_SOURCE_SHA256 = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"
MARKER = bytes.fromhex("b58983d2")
EXPECTED_TAIL_HEX = "0bf95bf6dc88fa81d3fec8fa811c2c33"


class DiagnosticError(Exception):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise DiagnosticError(message)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def occurrences(blob: bytes, needle: bytes) -> list[int]:
    found = []
    start = 0
    while True:
        pos = blob.find(needle, start)
        if pos < 0:
            return found
        found.append(pos)
        start = pos + 1


def main() -> int:
    require(SOURCE.is_file(), f"French payload missing: {SOURCE}")
    require(FORGE.is_file(), f"DataPC.forge missing: {FORGE}")

    payload = SOURCE.read_bytes()
    require(len(payload) == EXPECTED_SOURCE_BYTES, "Unexpected French payload size")
    require(sha(payload) == EXPECTED_SOURCE_SHA256, "French payload baseline SHA-256 mismatch")

    with FORGE.open("rb") as f:
        f.seek(RESOURCE_OFFSET)
        resource_header = f.read(RESOURCE_HEADER_BYTES)
        forge_payload = f.read(FORGE_INDEX_LENGTH - 4)

    require(len(resource_header) == RESOURCE_HEADER_BYTES, "Truncated 444-byte resource header")
    require(len(forge_payload) == EXPECTED_SOURCE_BYTES, "Unexpected Forge payload slice length")
    require(forge_payload == payload, "French payload does not match the known DataPC.forge slice")

    marker_positions = occurrences(payload, MARKER)
    require(len(marker_positions) == 1, f"Expected one indexed marker, found {len(marker_positions)}")
    marker_pos = marker_positions[0]
    require(marker_pos + 8 <= len(payload), "Truncated marker/length field")

    length_raw = payload[marker_pos + 4:marker_pos + 8]
    length_le = struct.unpack("<I", length_raw)[0]
    length_be = struct.unpack(">I", length_raw)[0]
    indexed_start = marker_pos + 8
    indexed_physical_length = len(payload) - indexed_start
    tail_length = indexed_physical_length - length_le
    require(tail_length >= 0, "Embedded little-endian length exceeds physical indexed data")
    tail = payload[indexed_start + length_le:]
    require(tail.hex() == EXPECTED_TAIL_HEX, "Opaque tail differs from audited 16-byte baseline")
    require(tail_length == 16, "Expected 16-byte unclassified indexed tail")

    candidates = {}
    for value in (FORGE_INDEX_LENGTH, EXPECTED_SOURCE_BYTES, length_le, indexed_physical_length):
        candidates[str(value)] = {
            "little_endian_u32_offsets": occurrences(resource_header, struct.pack("<I", value)),
            "big_endian_u32_offsets": occurrences(resource_header, struct.pack(">I", value)),
        }

    report = {
        "status": "FRENCH_PACKAGE_FRAMING_DIAGNOSTIC",
        "read_only": True,
        "forge_path": str(FORGE),
        "resource_offset": RESOURCE_OFFSET,
        "resource_header_bytes": len(resource_header),
        "resource_header_sha256": sha(resource_header),
        "resource_header_hex": resource_header.hex(),
        "forge_index_length_from_known_index": FORGE_INDEX_LENGTH,
        "payload_offset_from_resource_start": RESOURCE_HEADER_BYTES,
        "forge_payload_bytes": len(forge_payload),
        "forge_payload_matches_extracted_source": True,
        "payload_sha256": sha(payload),
        "marker_offset_in_payload": marker_pos,
        "marker_hex": MARKER.hex(),
        "embedded_length_field_offset_in_payload": marker_pos + 4,
        "embedded_length_raw_hex": length_raw.hex(),
        "embedded_length_u32_little_endian": length_le,
        "embedded_length_u32_big_endian": length_be,
        "indexed_data_start_in_payload": indexed_start,
        "indexed_data_physical_bytes": indexed_physical_length,
        "difference_physical_minus_embedded_le_length": tail_length,
        "unclassified_tail_hex": tail.hex(),
        "resource_header_exact_value_byte_candidates": candidates,
        "interpretation_limits": [
            "This diagnostic confirms the extracted payload against the known Forge resource slice.",
            "It reports the embedded length field in both byte orders but does not assign undocumented semantics to it.",
            "The 16-byte tail remains opaque and must be preserved byte-for-byte.",
            "No package bytes, Forge bytes, CSV, or game files are modified.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("STATUS:", report["status"])
    print("Forge payload matches extracted source:", report["forge_payload_matches_extracted_source"])
    print("Resource header bytes/SHA-256:", len(resource_header), report["resource_header_sha256"])
    print("Marker offset:", marker_pos, "| marker:", MARKER.hex())
    print("Embedded length raw:", length_raw.hex(), "| LE:", length_le, "| BE:", length_be)
    print("Indexed physical bytes:", indexed_physical_length)
    print("Unclassified tail bytes:", tail_length, "| hex:", tail.hex())
    print("Report:", OUT)
    print("Read-only framing diagnostic complete; unknown fields remain uninterpreted.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (DiagnosticError, OSError, struct.error) as exc:
        raise SystemExit(f"FRAMING DIAGNOSTIC FAILED: {exc}")
