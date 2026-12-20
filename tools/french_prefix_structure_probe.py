#!/usr/bin/env python3
"""Read-only byte-layout probe for the 123-byte French package prefix."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
OUT = ROOT / "extracted" / "french_prefix_structure_probe.json"
EXPECTED_SHA256 = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"
PREFIX_LENGTH = 123
KNOWN_RESOURCE_ID_REVERSED = bytes.fromhex("eee06c17")
KNOWN_MAGIC_CANDIDATE = bytes.fromhex("33aafb5799fa0410")
KNOWN_NAME_PREFIX = b"LocalizationPackage_French_Subtitles"


class ProbeError(Exception):
    pass


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def all_offsets(data: bytes, needle: bytes) -> list[int]:
    out = []
    pos = 0
    while True:
        pos = data.find(needle, pos)
        if pos < 0:
            return out
        out.append(pos)
        pos += 1


def hex_rows(data: bytes, width: int = 8) -> list[dict]:
    rows = []
    for off in range(0, len(data), width):
        chunk = data[off:off + width]
        rows.append({
            "offset": off,
            "hex": chunk.hex(" "),
            "ascii": "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk),
        })
    return rows


def main() -> int:
    if not SOURCE.is_file():
        raise ProbeError(f"French payload not found: {SOURCE}")
    raw = SOURCE.read_bytes()
    if len(raw) != 140554 or sha(raw) != EXPECTED_SHA256:
        raise ProbeError("French baseline size/SHA-256 mismatch")
    prefix = raw[:PREFIX_LENGTH]

    magic_offsets = all_offsets(prefix, KNOWN_MAGIC_CANDIDATE)
    resource_id_offsets = all_offsets(prefix, KNOWN_RESOURCE_ID_REVERSED)
    name_offsets = all_offsets(prefix, KNOWN_NAME_PREFIX)
    repeats = []
    for a in range(PREFIX_LENGTH):
        for b in range(a + 1, PREFIX_LENGTH):
            max_len = min(PREFIX_LENGTH - a, PREFIX_LENGTH - b)
            n = 0
            while n < max_len and prefix[a + n] == prefix[b + n]:
                n += 1
            if n >= 8:
                repeats.append({"offset_a": a, "offset_b": b, "length": n, "hex": prefix[a:a+n].hex()})
    # Keep only maximal non-contained repeated ranges to make the report readable.
    maximal = []
    for item in sorted(repeats, key=lambda x: (-x["length"], x["offset_a"], x["offset_b"])):
        if not any(
            item["offset_a"] >= m["offset_a"] and
            item["offset_b"] >= m["offset_b"] and
            item["offset_a"] + item["length"] <= m["offset_a"] + m["length"] and
            item["offset_b"] + item["length"] <= m["offset_b"] + m["length"]
            for m in maximal
        ):
            maximal.append(item)

    report = {
        "status": "PREFIX_STRUCTURE_PROBED",
        "read_only": True,
        "payload_bytes": len(raw),
        "payload_sha256": sha(raw),
        "prefix_range": [0, PREFIX_LENGTH],
        "prefix_sha256": sha(prefix),
        "prefix_hex": prefix.hex(),
        "prefix_rows_8_bytes": hex_rows(prefix, 8),
        "known_pattern_offsets": {
            "magic_candidate_33aafb5799fa0410": magic_offsets,
            "resource_id_reversed_eee06c17": resource_id_offsets,
            "resource_name_prefix": name_offsets,
        },
        "longest_repeated_byte_ranges": maximal[:30],
        "selected_slices": {
            "bytes_0_41": prefix[0:41].hex(),
            "bytes_41_82": prefix[41:82].hex(),
            "bytes_82_123": prefix[82:123].hex(),
            "bytes_0_8": prefix[0:8].hex(),
            "bytes_41_49": prefix[41:49].hex(),
            "bytes_27_31": prefix[27:31].hex(),
        },
        "limits": [
            "Offsets and byte repetitions are observations only; no field meanings are assigned.",
            "The resource ID byte-order match is not proof of the surrounding structure.",
            "All 123 prefix bytes must remain opaque and byte-identical until independently decoded.",
            "No source or game files are modified.",
        ],
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", report["status"])
    print("Prefix bytes:", len(prefix), "| SHA-256:", sha(prefix))
    print("Magic candidate offsets:", magic_offsets)
    print("Reversed resource ID offsets:", resource_id_offsets)
    print("Resource name prefix offsets:", name_offsets)
    print("Selected slices:")
    for name, value in report["selected_slices"].items():
        print(" ", name, value)
    print("Longest repeated ranges:")
    for item in report["longest_repeated_byte_ranges"][:15]:
        print(" ", item)
    print("Full offset dump/report:", OUT)
    print("Read-only prefix structure probe complete.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ProbeError, OSError) as exc:
        raise SystemExit(f"PREFIX STRUCTURE PROBE FAILED: {exc}")
