#!/usr/bin/env python3
"""Read-only context map for candidate French Forge resource IDs.

Maps every exact occurrence of the candidate 4-byte IDs found in the 444-byte
resource headers. Prints each occurrence's absolute offset, delta from its
resource start, alignment, and surrounding bytes. Uses mmap and does not
modify either Forge file.
"""
from __future__ import annotations
import hashlib, json, mmap
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" /
        "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood")
FORGES = (GAME / "DataPC.forge", GAME / "DataPC_extra.forge")
OUT = ROOT / "extracted" / "french_forge_resource_id_context_map.json"
FILEDATA = b"FILEDATA"
NAME_PREFIX = b"LocalizationPackage_French"
HEADER_BYTES = 444
ID_OFFSET = 391
WINDOW_BEFORE = 32
WINDOW_AFTER = 48

def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def find_all(mm, needle: bytes) -> list[int]:
    found, p = [], 0
    while True:
        p = mm.find(needle, p)
        if p < 0: return found
        found.append(p)
        p += 1

def main() -> int:
    reports = []
    for path in FORGES:
        if not path.is_file():
            reports.append({"file": path.name, "status": "MISSING"})
            continue
        resources = []
        with path.open("rb") as f:
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                names = find_all(mm, NAME_PREFIX)
                for name_pos in names:
                    start = name_pos - len(FILEDATA)
                    if start < 0 or mm[start:name_pos] != FILEDATA:
                        continue
                    header_end = start + HEADER_BYTES
                    if header_end > len(mm):
                        continue
                    header = mm[start:header_end]
                    nul = header.find(b"\\x00", len(FILEDATA))
                    if nul < 0: nul = min(len(header), len(FILEDATA) + 128)
                    name = header[len(FILEDATA):nul].decode("ascii", "replace")
                    raw_id = header[ID_OFFSET:ID_OFFSET + 4]
                    if len(raw_id) != 4: continue
                    hits = find_all(mm, raw_id)
                    occurrences = []
                    for pos in hits:
                        lo = max(0, pos - WINDOW_BEFORE)
                        hi = min(len(mm), pos + len(raw_id) + WINDOW_AFTER)
                        occurrences.append({
                            "absolute_offset": pos,
                            "delta_from_resource_start": pos - start,
                            "delta_from_resource_header_id": pos - (start + ID_OFFSET),
                            "mod_4": pos % 4,
                            "context_start": lo,
                            "context_hex": mm[lo:hi].hex()
                        })
                    resources.append({
                        "resource_name": name,
                        "resource_start": start,
                        "header_id_offset": start + ID_OFFSET,
                        "candidate_id_hex": raw_id.hex(),
                        "candidate_id_u32_le": int.from_bytes(raw_id, "little"),
                        "occurrence_count": len(hits),
                        "occurrences": occurrences
                    })
                reports.append({
                    "file": path.name,
                    "bytes": len(mm),
                    "sha256": sha_file(path),
                    "resources": resources
                })
    result = {
        "status": "FRENCH_FORGE_RESOURCE_ID_CONTEXT_MAP_COMPLETE",
        "read_only": True,
        "forges": reports,
        "limits": [
            "Candidate IDs remain unconfirmed identifiers.",
            "Occurrence context is descriptive only; no record or index schema is inferred.",
            "No Forge files or payloads are modified."
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    print("STATUS:", result["status"])
    for forge in reports:
        print("\\nFORGE:", forge["file"], "| bytes:", forge.get("bytes", "n/a"))
        for item in forge.get("resources", []):
            print("\\nRESOURCE:", item["resource_name"], "| start:", item["resource_start"],
                  "| ID:", item["candidate_id_hex"], "| hits:", item["occurrence_count"])
            for occ in item["occurrences"]:
                print(" @", occ["absolute_offset"], "| delta:", occ["delta_from_resource_start"],
                      "| id-delta:", occ["delta_from_resource_header_id"],
                      "| mod4:", occ["mod_4"])
                print("  ", occ["context_hex"])
    print("\\nReport:", OUT)
    print("Read-only context map complete.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
