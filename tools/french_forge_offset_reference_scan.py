#!/usr/bin/env python3
"""Read-only scan for references to LocalizationPackage resource offsets and IDs.

Uses the previously validated header/directory correlation report. Searches
DataPC.forge for little- and big-endian 32-bit encodings of resource starts,
ends, directory-entry positions, and candidate IDs. This is an occurrence map,
not a claim that every hit is an index pointer.
"""
from pathlib import Path
import json, mmap, hashlib

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" /
        "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood")
FORGE = GAME / "DataPC.forge"
REPORT = ROOT / "extracted" / "french_forge_global_directory_correlation.json"
OUT = ROOT / "extracted" / "french_forge_offset_reference_scan.json"
DIRECTORY_LIMIT = 2 * 1024 * 1024
MAX_HITS_PER_VALUE = 256

def find_hits(mm, needle):
    hits, p = [], 0
    while True:
        p = mm.find(needle, p)
        if p < 0:
            break
        hits.append(p)
        if len(hits) >= MAX_HITS_PER_VALUE:
            break
        p += 1
    return hits

def sha_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def main():
    if not FORGE.is_file() or not REPORT.is_file():
        raise SystemExit("ERROR: required Forge or correlation report is missing")
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    entries = report.get("validated_directory_entries", [])
    headers = report.get("resource_headers", [])
    if not entries or not headers:
        raise SystemExit("ERROR: correlation report has no resource records")

    targets = {}
    def add(label, value, kind):
        if not isinstance(value, int) or value < 0 or value > 0xffffffff:
            return
        key = (value, kind)
        targets.setdefault(key, []).append(label)

    for e in entries:
        add(e["name"] + ":start", e["resource_start"], "resource_start")
        add(e["name"] + ":end", e["directory_end_offset"], "resource_end")
        add(e["name"] + ":directory_record", e["directory_entry_offset"], "directory_record_offset")
        add(e["name"] + ":ID", int(e["resource_id_hex"], 16), "resource_id_as_u32_be")
    linked = {(e["name"], e["resource_start"]) for e in entries}
    for h in headers:
        if (h["name"], h["start"]) not in linked:
            add(h["name"] + ":start", h["start"], "unlinked_header_start")
            add(h["name"] + ":ID", int(h["id_hex"], 16), "unlinked_resource_id_as_u32_be")

    rows = []
    with FORGE.open("rb") as f:
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            for (value, kind), labels in sorted(targets.items()):
                for endian in ("little", "big"):
                    needle = value.to_bytes(4, endian)
                    hits = find_hits(mm, needle)
                    rows.append({
                        "value": value,
                        "value_hex": needle.hex(),
                        "endian": endian,
                        "kind": kind,
                        "labels": labels,
                        "total_hits_capped": len(hits),
                        "hits_capped": hits,
                        "hits_in_first_2MiB": [x for x in hits if x < DIRECTORY_LIMIT],
                        "hits_after_first_2MiB": [x for x in hits if x >= DIRECTORY_LIMIT],
                        "cap_reached": len(hits) >= MAX_HITS_PER_VALUE
                    })

    result = {
        "status": "FRENCH_FORGE_OFFSET_REFERENCE_SCAN_COMPLETE",
        "forge_bytes": FORGE.stat().st_size,
        "forge_sha256": sha_file(FORGE),
        "source_correlation_forge_sha256": report.get("forge_sha256"),
        "directory_search_limit": DIRECTORY_LIMIT,
        "resource_entries_scanned": len(entries),
        "resource_headers_scanned": len(headers),
        "values_scanned": len(targets),
        "occurrence_rows": rows,
        "read_only": True,
        "limits": [
            "Occurrences are byte-pattern matches only; they are not automatically interpreted as pointers.",
            "Only 32-bit little- and big-endian values are scanned.",
            "At most 256 hits are retained per value and byte order.",
            "This scan cannot establish undocumented checksums, hashes, signatures, or secondary-index semantics."
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", result["status"])
    print("Forge SHA matches correlation report:", result["forge_sha256"] == result["source_correlation_forge_sha256"])
    print("Resource entries:", len(entries), "| headers:", len(headers), "| values:", len(targets))
    for row in rows:
        if row["hits_capped"]:
            print(row["kind"], "|", ",".join(row["labels"]), "|", row["endian"],
                  "| value:", row["value"], "| total hits capped:", row["total_hits_capped"],
                  "| first 2MiB:", row["hits_in_first_2MiB"],
                  "| elsewhere:", row["hits_after_first_2MiB"])
    print("Report:", OUT)
    print("Read-only; no Forge changes.")
    return 0 if result["forge_sha256"] == result["source_correlation_forge_sha256"] else 2

if __name__ == "__main__":
    raise SystemExit(main())
