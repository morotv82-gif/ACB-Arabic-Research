#!/usr/bin/env python3
"""Read-only growth-feasibility probe for the ACB French subtitle Forge resource.

Verifies the original French payload at its known Forge location, compares the
Arabic candidate size, and reports raw occurrences of candidate/original length
values plus the next FILEDATA marker. It does not assign semantics to unknown
Forge fields and never modifies the Forge, source payload, or candidate.
"""
from __future__ import annotations

import hashlib
import json
import mmap
import struct
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage/shared/Download/1DMP/General/"
        "Assassins-Creed-Brotherhood-apkvision/Assassins Creed Brotherhood")
FORGE = GAME / "DataPC.forge"
FRENCH = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
CANDIDATE = ROOT / "roundtrip_tests" / "Arabic_Translation_Compressed_Candidate.bin"
OUT = ROOT / "extracted" / "french_forge_growth_feasibility_audit.json"

RESOURCE_OFFSET = 43381208
RESOURCE_HEADER_BYTES = 444
ORIGINAL_FORGE_INDEX_LENGTH = 140558
ORIGINAL_PAYLOAD_BYTES = 140554
ORIGINAL_SHA256 = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"
CANDIDATE_SHA256 = "a5043442b31257449c192e122bc23d302ed729354ad4c2c5349d1d7765141563"
FILEDATA = b"FILEDATA"
RESOURCE_NAME = b"LocalizationPackage_French_Subtitles"

class AuditError(Exception):
    pass

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def occurrences(data, needle: bytes, limit: int = 100, start: int = 0) -> list[int]:
    found = []
    pos = start
    while len(found) < limit:
        pos = data.find(needle, pos)
        if pos < 0:
            break
        found.append(pos)
        pos += 1
    return found

def main() -> int:
    for path in (FORGE, FRENCH, CANDIDATE):
        if not path.is_file():
            raise AuditError(f"Required file missing: {path}")

    french = FRENCH.read_bytes()
    candidate = CANDIDATE.read_bytes()
    if len(french) != ORIGINAL_PAYLOAD_BYTES or sha(french) != ORIGINAL_SHA256:
        raise AuditError("French source does not match the audited immutable baseline")
    if sha(candidate) != CANDIDATE_SHA256:
        raise AuditError("Arabic candidate SHA-256 differs from the verified round-trip candidate")

    candidate_marker = candidate.find(bytes.fromhex("b58983d2"))
    if candidate_marker < 0 or candidate.find(bytes.fromhex("b58983d2"), candidate_marker + 1) >= 0:
        raise AuditError("Arabic candidate marker is missing or ambiguous")
    candidate_indexed_len = struct.unpack_from("<I", candidate, candidate_marker + 4)[0]
    candidate_physical_indexed = len(candidate) - (candidate_marker + 8)
    candidate_tail = candidate_physical_indexed - candidate_indexed_len
    if candidate_tail != 16:
        raise AuditError(f"Candidate opaque tail boundary changed: expected 16 bytes, got {candidate_tail}")

    old_end = RESOURCE_OFFSET + RESOURCE_HEADER_BYTES + ORIGINAL_PAYLOAD_BYTES
    with FORGE.open("rb") as stream:
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            if len(mm) < old_end:
                raise AuditError("Forge file is shorter than the known resource payload end")
            header = mm[RESOURCE_OFFSET:RESOURCE_OFFSET + RESOURCE_HEADER_BYTES]
            forge_payload = mm[RESOURCE_OFFSET + RESOURCE_HEADER_BYTES:old_end]
            if forge_payload != french:
                raise AuditError("Known French payload slice no longer matches the immutable source")

            old_values = {
                "forge_index_length": ORIGINAL_FORGE_INDEX_LENGTH,
                "payload_bytes": ORIGINAL_PAYLOAD_BYTES,
                "candidate_total_bytes": len(candidate),
                "candidate_forge_index_length_hypothesis": len(candidate) + 4,
                "candidate_embedded_indexed_length": candidate_indexed_len,
                "candidate_physical_indexed_bytes": candidate_physical_indexed,
            }
            value_scans = {}
            for label, value in old_values.items():
                le = struct.pack("<I", value)
                be = struct.pack(">I", value)
                value_scans[label] = {
                    "value": value,
                    "little_endian_header_offsets": occurrences(header, le),
                    "big_endian_header_offsets": occurrences(header, be),
                    "little_endian_forge_offsets_first_100": occurrences(mm, le),
                    "big_endian_forge_offsets_first_100": occurrences(mm, be),
                }

            next_filedatas = occurrences(mm, FILEDATA, 20, start=old_end)
            next_records = []
            for rel in next_filedatas:
                absolute = old_end + rel
                name_start = absolute + len(FILEDATA)
                name_end = mm.find(b"\x00", name_start, min(len(mm), name_start + 256))
                raw_name = mm[name_start:name_end if name_end >= 0 else min(len(mm), name_start + 128)]
                next_records.append({
                    "absolute_offset": absolute,
                    "distance_from_original_payload_end": rel,
                    "following_name_ascii": raw_name.decode("ascii", "replace"),
                })

            result = {
                "status": "FRENCH_FORGE_GROWTH_FEASIBILITY_AUDIT_COMPLETE",
                "read_only": True,
                "forge_path": str(FORGE),
                "forge_bytes": len(mm),
                "resource_offset": RESOURCE_OFFSET,
                "resource_header_bytes": len(header),
                "resource_header_sha256": sha(header),
                "original_payload_bytes": len(french),
                "original_payload_sha256": sha(french),
                "original_payload_matches_forge": True,
                "original_forge_index_length_from_prior_audit": ORIGINAL_FORGE_INDEX_LENGTH,
                "original_resource_end_offset": old_end,
                "candidate_bytes": len(candidate),
                "candidate_sha256": sha(candidate),
                "candidate_marker_offset": candidate_marker,
                "candidate_embedded_indexed_length": candidate_indexed_len,
                "candidate_physical_indexed_bytes": candidate_physical_indexed,
                "candidate_opaque_tail_bytes": candidate_tail,
                "candidate_forge_index_length_hypothesis": len(candidate) + 4,
                "candidate_growth_vs_original_payload_bytes": len(candidate) - len(french),
                "resource_header_hex": header.hex(),
                "length_value_occurrence_scans": value_scans,
                "next_filedatas_after_original_payload_end": next_records,
                "interpretation_limits": [
                    "The candidate round-trip and 16-byte tail are checked independently.",
                    "The candidate Forge index-length value is a hypothesis derived from the observed original relation (140558 = 140554 + 4), not a proven field meaning.",
                    "Raw integer occurrences in a Forge file are correlations only; they do not identify archive-index records.",
                    "A following FILEDATA marker is reported as a boundary clue only, not proof of complete resource framing.",
                    "No Forge, original payload, candidate, or game file is modified.",
                    "This audit does not authorize injection or establish that the game accepts a five-table localization package."
                ]
            }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", result["status"])
    print("Original French payload matches Forge:", result["original_payload_matches_forge"])
    print("Original resource end:", result["original_resource_end_offset"])
    print("Candidate bytes:", result["candidate_bytes"], "| growth:", result["candidate_growth_vs_original_payload_bytes"])
    print("Candidate indexed length:", result["candidate_embedded_indexed_length"], "| opaque tail:", result["candidate_opaque_tail_bytes"])
    print("Candidate Forge index-length hypothesis:", result["candidate_forge_index_length_hypothesis"])
    print("Next FILEDATA candidates:", len(result["next_filedatas_after_original_payload_end"]))
    for item in result["next_filedatas_after_original_payload_end"][:8]:
        print(" FILEDATA @", item["absolute_offset"], "| +", item["distance_from_original_payload_end"], "|", item["following_name_ascii"])
    print("Report:", OUT)
    print("Read-only only; no archive metadata semantics inferred.")
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AuditError, OSError, ValueError, struct.error) as exc:
        raise SystemExit(f"FORGE GROWTH FEASIBILITY AUDIT FAILED: {exc}")
