#!/usr/bin/env python3
"""Read-only correlation audit for French LocalizationPackage resource IDs.

Finds FILEDATA records whose 444-byte headers contain French LocalizationPackage
names, extracts the previously observed candidate 4-byte ID at header offset
391, and scans both known Forge files for exact little-/big-endian occurrences.
No undocumented field is assigned meaning and no file is modified.
"""
from __future__ import annotations
import hashlib, json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" /
        "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood")
FORGES = (GAME / "DataPC.forge", GAME / "DataPC_extra.forge")
OUT = ROOT / "extracted" / "french_forge_resource_id_occurrence_audit.json"
FILEDATA = b"FILEDATA"
NAME_PREFIX = b"LocalizationPackage_French"
HEADER_BYTES = 444
ID_OFFSET = 391
MARKER = bytes.fromhex("b58983d2")

def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()

def all_positions(blob: bytes, needle: bytes) -> list[int]:
    out, p = [], 0
    while True:
        p = blob.find(needle, p)
        if p < 0: return out
        out.append(p)
        p += 1

def scan(path: Path) -> dict:
    if not path.is_file():
        return {"file": path.name, "status": "MISSING"}
    blob = path.read_bytes()
    names = all_positions(blob, NAME_PREFIX)
    resources = []
    rejected = 0
    for name_pos in names:
        start = name_pos - len(FILEDATA)
        if start < 0 or blob[start:name_pos] != FILEDATA:
            rejected += 1
            continue
        end = start + HEADER_BYTES
        if end > len(blob):
            resources.append({"resource_offset": start, "status": "TRUNCATED_HEADER"})
            continue
        header = blob[start:end]
        nul = header.find(b"\\x00", len(FILEDATA))
        if nul < 0: nul = min(128, len(header))
        name = header[len(FILEDATA):nul].decode("ascii", "replace")
        raw_id = header[ID_OFFSET:ID_OFFSET + 4]
        if len(raw_id) != 4:
            resources.append({"resource_offset": start, "name": name, "status": "ID_OUT_OF_BOUNDS"})
            continue
        le_hits = all_positions(blob, raw_id)
        be_hits = all_positions(blob, raw_id[::-1])
        marker_hits = all_positions(blob[end:min(len(blob), end + 4096)], MARKER)
        resources.append({
            "resource_offset": start,
            "name": name,
            "header_sha256": sha(header),
            "candidate_id_header_offset": ID_OFFSET,
            "candidate_id_raw_hex": raw_id.hex(),
            "candidate_id_u32_le": int.from_bytes(raw_id, "little"),
            "candidate_id_occurrences_little_endian": le_hits[:100],
            "candidate_id_occurrence_count_little_endian": len(le_hits),
            "candidate_id_occurrences_big_endian": be_hits[:100],
            "candidate_id_occurrence_count_big_endian": len(be_hits),
            "candidate_id_occurrences_near_header": [
                p for p in le_hits if start - 512 <= p <= end + 512
            ],
            "marker_offsets_relative_to_payload_start_within_4096": marker_hits,
            "status": "FRENCH_RESOURCE_ID_CORRELATED"
        })
    return {
        "file": path.name,
        "bytes": len(blob),
        "sha256": sha(blob),
        "french_name_occurrences": len(names),
        "valid_filedat_records": len(resources),
        "rejected_name_occurrences": rejected,
        "resources": resources
    }

def main() -> int:
    reports = [scan(p) for p in FORGES]
    result = {
        "status": "FRENCH_FORGE_RESOURCE_ID_OCCURRENCE_AUDIT_COMPLETE",
        "read_only": True,
        "resource_header_candidate_id_offset": ID_OFFSET,
        "forge_files": reports,
        "interpretation_limits": [
            "The four bytes at resource-header offset 391 remain a candidate identifier, not a confirmed ID field.",
            "Exact byte occurrences are correlations only; a match does not prove an index entry or record layout.",
            "The audit is limited to French-named LocalizationPackage resources and does not inspect unrelated resource payloads.",
            "No Forge, extracted payload, or candidate file is modified."
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    print("STATUS:", result["status"])
    for forge in reports:
        print("\\nFORGE:", forge["file"], "| bytes:", forge.get("bytes", "n/a"))
        print("French name occurrences:", forge.get("french_name_occurrences", 0),
              "| valid FILEDATA records:", forge.get("valid_filedat_records", 0))
        for item in forge.get("resources", []):
            print(" ", item.get("name", "unknown"), "| offset:", item["resource_offset"],
                  "| ID:", item.get("candidate_id_raw_hex", "n/a"),
                  "| LE occurrences:", item.get("candidate_id_occurrence_count_little_endian", "n/a"),
                  "| BE occurrences:", item.get("candidate_id_occurrence_count_big_endian", "n/a"),
                  "| marker candidates:", item.get("marker_offsets_relative_to_payload_start_within_4096", []))
    print("\\nReport:", OUT)
    print("Read-only correlation audit complete; no index semantics inferred.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
