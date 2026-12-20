#!/usr/bin/env python3
"""Read-only correlation probe: French payload prefix vs its Forge resource header.

No field semantics are assumed. The script verifies the known payload baseline,
reads the 444-byte resource header at the previously audited Forge offset,
and reports exact byte-pattern occurrences plus a compact word/ASCII view.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
GAME = Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" / "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood"
FORGE = GAME / "DataPC.forge"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
OUT = ROOT / "extracted" / "french_forge_header_correlation.json"

EXPECTED_PAYLOAD_SHA256 = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"
RESOURCE_OFFSET = 43381208
RESOURCE_HEADER_BYTES = 444
RESOURCE_INDEX_LENGTH = 140558
PAYLOAD_BYTES = 140554
CANDIDATE_UNKNOWN = bytes.fromhex("01eee06c")
RESOURCE_ID_DISPLAY = "176ce0ee"
PATTERNS = {
    "candidate_unknown_raw_le": CANDIDATE_UNKNOWN,
    "resource_id_hex_as_bytes": bytes.fromhex(RESOURCE_ID_DISPLAY),
    "resource_id_reversed_bytes": bytes.fromhex(RESOURCE_ID_DISPLAY)[::-1],
    "candidate_package_prefix_8": None,
}


class ProbeError(Exception):
    pass


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def occurrences(haystack: bytes, needle: bytes) -> list[int]:
    if not needle:
        return []
    found = []
    start = 0
    while True:
        pos = haystack.find(needle, start)
        if pos < 0:
            return found
        found.append(pos)
        start = pos + 1


def printable_runs(data: bytes, minimum: int = 4) -> list[dict]:
    runs = []
    start = None
    for i, b in enumerate(data + b"\x00"):
        if 32 <= b <= 126:
            if start is None:
                start = i
        elif start is not None:
            if i - start >= minimum:
                runs.append({"offset": start, "ascii": data[start:i].decode("ascii", "replace")})
            start = None
    return runs


def main() -> int:
    if not SOURCE.is_file():
        raise ProbeError(f"French payload not found: {SOURCE}")
    if not FORGE.is_file():
        raise ProbeError(f"DataPC.forge not found: {FORGE}")

    payload = SOURCE.read_bytes()
    if len(payload) != PAYLOAD_BYTES or sha(payload) != EXPECTED_PAYLOAD_SHA256:
        raise ProbeError("French payload size/SHA-256 does not match audited baseline")

    with FORGE.open("rb") as f:
        f.seek(RESOURCE_OFFSET)
        resource_header = f.read(RESOURCE_HEADER_BYTES)
    if len(resource_header) != RESOURCE_HEADER_BYTES:
        raise ProbeError("Could not read the complete 444-byte Forge resource header")

    prefix = payload[:123]
    patterns = dict(PATTERNS)
    patterns["candidate_package_prefix_8"] = prefix[:8]
    pattern_results = {}
    for name, pattern in patterns.items():
        pattern_results[name] = {
            "hex": pattern.hex(),
            "length": len(pattern),
            "forge_header_occurrences": occurrences(resource_header, pattern),
            "payload_prefix_occurrences": occurrences(prefix, pattern),
        }

    words = []
    for off in range(0, RESOURCE_HEADER_BYTES - 3, 4):
        chunk = resource_header[off:off + 4]
        words.append({"offset": off, "hex": chunk.hex(), "u32_le": int.from_bytes(chunk, "little"), "u32_be": int.from_bytes(chunk, "big")})

    report = {
        "status": "FORGE_HEADER_CORRELATION_COMPLETE",
        "read_only": True,
        "forge_path": str(FORGE),
        "forge_size": FORGE.stat().st_size,
        "resource_offset": RESOURCE_OFFSET,
        "resource_header_bytes": len(resource_header),
        "resource_header_sha256": sha(resource_header),
        "resource_index_length_from_prior_audit": RESOURCE_INDEX_LENGTH,
        "payload_bytes": len(payload),
        "payload_sha256": sha(payload),
        "payload_prefix_123_hex": prefix.hex(),
        "payload_prefix_123_ascii_runs": printable_runs(prefix),
        "resource_header_hex": resource_header.hex(),
        "resource_header_ascii_runs": printable_runs(resource_header),
        "pattern_correlations": pattern_results,
        "resource_header_u32_words_le_be": words,
        "limits": [
            "This is a byte-correlation report only; no Forge header fields are assigned meanings.",
            "The resource ID display string is tested in both byte orders without assuming its storage encoding.",
            "The unknown four-byte value 01eee06c remains unknown unless independently corroborated.",
            "No Forge or payload bytes are modified.",
        ],
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", report["status"])
    print("Forge resource header:", RESOURCE_OFFSET, "bytes:", len(resource_header), "SHA-256:", sha(resource_header))
    print("Payload prefix [0,123) SHA-256:", sha(prefix))
    for name, item in pattern_results.items():
        print(name, "hex=", item["hex"], "Forge offsets=", item["forge_header_occurrences"], "prefix offsets=", item["payload_prefix_occurrences"])
    print("Payload prefix ASCII runs:", report["payload_prefix_123_ascii_runs"])
    print("Forge header ASCII runs:", report["resource_header_ascii_runs"])
    print("Full byte-level details:", OUT)
    print("Read-only correlation probe complete; no semantics inferred.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ProbeError, OSError) as exc:
        raise SystemExit(f"FORGE HEADER CORRELATION FAILED: {exc}")
