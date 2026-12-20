#!/usr/bin/env python3
"""Read-only global inventory of FILEDATA resources and candidate directory records in multi/DataPC.forge."""
from pathlib import Path
import hashlib, json, mmap, struct

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" /
        "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood")
FORGE = GAME / "multi" / "DataPC.forge"
OUT = ROOT / "extracted" / "multi_forge_global_directory_inventory.json"
HEADER_SIZE = 444
ID_OFFSET = 391
DIRECTORY_LIMIT = 2 * 1024 * 1024
ENTRY_SIZE = 16

def sha_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def find_all(mm, needle, limit):
    hits, pos = [], 0
    end = min(len(mm), limit)
    while True:
        pos = mm.find(needle, pos, end)
        if pos < 0:
            return hits
        hits.append(pos)
        pos += 1

def main():
    if not FORGE.is_file():
        raise SystemExit("ERROR: multi/DataPC.forge not found: " + str(FORGE))
    resources = []
    with FORGE.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        pos = 0
        while True:
            pos = mm.find(b"FILEDATA", pos)
            if pos < 0:
                break
            if pos + HEADER_SIZE <= len(mm):
                header = mm[pos:pos + HEADER_SIZE]
                name_end = header.find(b"\x00", 8)
                if name_end > 8:
                    name = header[8:name_end].decode("ascii", "replace")
                    rid = header[ID_OFFSET:ID_OFFSET + 4]
                    if len(rid) == 4:
                        hits = []
                        for hit in find_all(mm, rid, DIRECTORY_LIMIT):
                            if hit + ENTRY_SIZE <= min(len(mm), DIRECTORY_LIMIT):
                                raw = mm[hit:hit + ENTRY_SIZE]
                                a, b, c = struct.unpack_from("<III", raw, 4)
                                hits.append({
                                    "offset": hit, "raw_hex": raw.hex(),
                                    "field1_u32": a, "field2_u32": b,
                                    "field3_u32": c,
                                    "candidate_start_using_root_formula": b - (a + 440),
                                    "candidate_size_plus_4": a == (b - pos - 440)
                                })
                        resources.append({
                            "name": name, "start": pos, "id_hex": rid.hex(),
                            "directory_id_occurrences": hits
                        })
            pos += 1
        resources.sort(key=lambda x: x["start"])
        for i, item in enumerate(resources):
            item["next_FILEDATA_start"] = resources[i + 1]["start"] if i + 1 < len(resources) else len(mm)
            item["physical_span_to_next_FILEDATA"] = item["next_FILEDATA_start"] - item["start"]
            for hit in item["directory_id_occurrences"]:
                hit["delta_candidate_start_to_actual"] = hit["candidate_start_using_root_formula"] - item["start"]
                hit["directory_end_minus_actual_start"] = hit["field2_u32"] - item["start"]

    result = {
        "status": "MULTI_FORGE_GLOBAL_DIRECTORY_INVENTORY_COMPLETE",
        "archive_bytes": FORGE.stat().st_size,
        "archive_sha256": sha_file(FORGE),
        "resource_header_count": len(resources),
        "directory_search_limit": DIRECTORY_LIMIT,
        "resources": resources,
        "read_only": True,
        "limits": [
            "The 4-byte value at header offset 391 is treated only as a candidate ID.",
            "All 16-byte records are raw observations; no directory schema is assumed.",
            "The root archive start formula is reported only as a comparison, not accepted as valid for multi.",
            "FILEDATA occurrences inside payloads may be false resource headers and require review."
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", result["status"])
    print("BYTES:", result["archive_bytes"], "| SHA256:", result["archive_sha256"])
    print("RESOURCE HEADERS:", len(resources))
    for r in resources:
        print("\\n", r["name"], "| start:", r["start"], "| next:", r["next_FILEDATA_start"],
              "| span:", r["physical_span_to_next_FILEDATA"], "| ID:", r["id_hex"])
        for h in r["directory_id_occurrences"]:
            print("  ENTRY:", h["offset"], "| raw:", h["raw_hex"],
                  "| size:", h["field1_u32"], "| end:", h["field2_u32"],
                  "| root-derived-start:", h["candidate_start_using_root_formula"],
                  "| delta:", h["delta_candidate_start_to_actual"])
    print("REPORT:", OUT)
    print("READ-ONLY: no archive bytes changed.")

if __name__ == "__main__":
    main()
