#!/usr/bin/env python3
"""Read-only global correlation of Forge resource headers and directory entries.

Scans DataPC.forge for FILEDATA + resource-name headers, extracts the candidate
4-byte ID at header +391, and searches the initial directory region for 16-byte
records whose ID and size/end arithmetic resolve exactly to that resource start.
No files are modified and no entries are rewritten.
"""
from pathlib import Path
import json, mmap, hashlib

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" /
        "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood")
FORGE = GAME / "DataPC.forge"
OUT = ROOT / "extracted" / "french_forge_global_directory_correlation.json"
FILEDATA = b"FILEDATA"
HEADER_SIZE = 444
ID_OFFSET = 391
DIRECTORY_LIMIT = 2 * 1024 * 1024
ENTRY_SIZE = 16
OVERHEAD = 440
PREFIXES = (b"LocalizationPackage_",)

def find_all(mm, needle, limit=None):
    hits, p = [], 0
    end = len(mm) if limit is None else min(len(mm), limit)
    while p < end:
        p = mm.find(needle, p, end)
        if p < 0: break
        hits.append(p)
        p += 1
    return hits

def sha_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()

def main():
    if not FORGE.is_file():
        raise SystemExit("ERROR: DataPC.forge missing: " + str(FORGE))
    matches, resource_headers = [], []
    with FORGE.open("rb") as f:
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            for marker in find_all(mm, FILEDATA):
                if marker + HEADER_SIZE > len(mm): continue
                header = mm[marker:marker+HEADER_SIZE]
                name_bytes = header[len(FILEDATA):]
                nul = name_bytes.find(b"\\x00")
                if nul < 0: continue
                name_raw = name_bytes[:nul]
                if not any(name_raw.startswith(p) for p in PREFIXES): continue
                name = name_raw.decode("ascii", "replace")
                rid = header[ID_OFFSET:ID_OFFSET+4]
                if len(rid) != 4: continue
                resource_headers.append({
                    "name": name, "start": marker, "id_hex": rid.hex(),
                    "header_id_offset": marker+ID_OFFSET
                })
                # Search candidate directory entries in first 2 MiB.
                for idpos in find_all(mm, rid, DIRECTORY_LIMIT):
                    if idpos + ENTRY_SIZE > DIRECTORY_LIMIT: continue
                    size = int.from_bytes(mm[idpos+4:idpos+8], "little")
                    end = int.from_bytes(mm[idpos+8:idpos+12], "little")
                    reserved = int.from_bytes(mm[idpos+12:idpos+16], "little")
                    derived = end - (size + OVERHEAD)
                    if derived == marker:
                        matches.append({
                            "name": name, "resource_start": marker,
                            "resource_id_hex": rid.hex(),
                            "directory_entry_offset": idpos,
                            "directory_size_field": size,
                            "directory_end_offset": end,
                            "reserved_u32": reserved,
                            "derived_start": derived,
                            "resource_span_bytes": end-marker,
                            "package_bytes_from_size_field": size-4
                        })
    matches.sort(key=lambda x: x["directory_entry_offset"])
    result = {
        "status": "FRENCH_FORGE_GLOBAL_DIRECTORY_CORRELATION_COMPLETE",
        "forge_bytes": FORGE.stat().st_size,
        "forge_sha256": sha_file(FORGE),
        "directory_search_limit": DIRECTORY_LIMIT,
        "resource_headers_found": len(resource_headers),
        "matching_directory_entries": len(matches),
        "resource_headers": resource_headers,
        "validated_directory_entries": matches,
        "read_only": True,
        "limits": [
            "Only LocalizationPackage_* resource headers are scanned.",
            "A matching entry is validated by ID and observed offset arithmetic, not by a documented schema.",
            "The search is limited to the first 2 MiB of DataPC.forge.",
            "No assumption is made that all resources use the same directory format."
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", result["status"])
    print("Forge bytes:", result["forge_bytes"], "| SHA256:", result["forge_sha256"])
    print("LocalizationPackage headers:", len(resource_headers))
    print("Validated directory entries:", len(matches))
    for x in matches:
        print("ENTRY", x["directory_entry_offset"], "|", x["name"],
              "| ID:", x["resource_id_hex"], "| size:", x["directory_size_field"],
              "| end:", x["directory_end_offset"], "| start:", x["derived_start"],
              "| span:", x["resource_span_bytes"])
    print("Report:", OUT)
    print("Read-only; no Forge changes.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
