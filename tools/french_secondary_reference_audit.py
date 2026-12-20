#!/usr/bin/env python3
"""Read-only classification of scanned LocalizationPackage references.

Cross-checks the existing first-2MiB byte-pattern scan against the correlated
directory records. It does not interpret arbitrary matches as pointers and
does not modify DataPC.forge.
"""
from pathlib import Path
import json, hashlib

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" /
        "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood")
FORGE = GAME / "DataPC.forge"
CORRELATION = ROOT / "extracted" / "french_forge_global_directory_correlation.json"
SCAN = ROOT / "extracted" / "french_forge_offset_reference_scan.json"
SIMULATION = ROOT / "extracted" / "french_subtitles_replacement_impact_simulation.json"
OUT = ROOT / "extracted" / "french_secondary_reference_audit.json"

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()

def main():
    for p in (FORGE, CORRELATION, SCAN, SIMULATION):
        if not p.is_file():
            raise SystemExit("ERROR: missing required file: " + str(p))
    corr = json.loads(CORRELATION.read_text(encoding="utf-8"))
    scan = json.loads(SCAN.read_text(encoding="utf-8"))
    sim = json.loads(SIMULATION.read_text(encoding="utf-8"))
    digest = sha256(FORGE)
    if digest != corr.get("forge_sha256") or digest != scan.get("forge_sha256"):
        raise SystemExit("ERROR: Forge SHA mismatch; regenerate source reports")
    if sim.get("source_report_forge_sha256") != digest:
        raise SystemExit("ERROR: simulation Forge SHA mismatch")
    if scan.get("status") != "FRENCH_FORGE_OFFSET_REFERENCE_SCAN_COMPLETE":
        raise SystemExit("ERROR: source scan is not complete")

    entries = corr.get("validated_directory_entries", [])
    headers = corr.get("resource_headers", [])
    rows = scan.get("occurrence_rows", [])
    row_map = {}
    for row in rows:
        for label in row.get("labels", []):
            row_map[(label, row.get("kind"), row.get("endian"))] = row

    # A directory record is 16 bytes in the observed correlation. These
    # intervals are used only to classify where a byte-pattern hit lies.
    record_intervals = []
    for e in entries:
        p = e["directory_entry_offset"]
        record_intervals.append((p, p + 16, e["name"]))

    def containing_record(offset):
        found = [name for a, b, name in record_intervals if a <= offset < b]
        return found

    classified = []
    missing = []
    for e in entries:
        for suffix, kind in (("start", "resource_start"), ("end", "resource_end"),
                             ("directory_record", "directory_record_offset")):
            label = e["name"] + ":" + suffix
            row = row_map.get((label, kind, "little"))
            if row is None:
                missing.append(label + " (little-endian scan row missing)")
                continue
            hits = row.get("hits_in_first_2MiB", [])
            classified.append({
                "label": label, "kind": kind, "value": row.get("value"),
                "hit_count": len(hits),
                "hits": [{"offset": p, "inside_directory_record": containing_record(p)}
                         for p in hits]
            })

    unlinked = []
    linked = {(e["name"], e["resource_start"]) for e in entries}
    for h in headers:
        if (h["name"], h["start"]) not in linked:
            for suffix, kind in (("start", "unlinked_header_start"),):
                label = h["name"] + ":" + suffix
                row = row_map.get((label, kind, "little"))
                if row is None:
                    missing.append(label + " (little-endian scan row missing)")
                    continue
                hits = row.get("hits_in_first_2MiB", [])
                unlinked.append({
                    "label": label, "kind": kind, "value": row.get("value"),
                    "hit_count": len(hits),
                    "hits": [{"offset": p, "inside_directory_record": containing_record(p)}
                             for p in hits]
                })

    # Summaries do not assert that a matching occurrence is a live pointer.
    summary = {}
    for kind in ("resource_start", "resource_end", "directory_record_offset",
                 "unlinked_header_start"):
        group = [x for x in classified + unlinked if x["kind"] == kind] if kind != "unlinked_header_start" else unlinked
        summary[kind] = {
            "values": len(group),
            "with_no_hits": sum(x["hit_count"] == 0 for x in group),
            "with_one_hit": sum(x["hit_count"] == 1 for x in group),
            "with_multiple_hits": sum(x["hit_count"] > 1 for x in group)
        }

    result = {
        "status": "FRENCH_SECONDARY_REFERENCE_AUDIT_COMPLETE" if not missing else "FRENCH_SECONDARY_REFERENCE_AUDIT_INCOMPLETE",
        "read_only": True,
        "forge_sha256": digest,
        "scan_region_bytes": scan.get("directory_search_limit"),
        "directory_entries": len(entries),
        "resource_headers": len(headers),
        "classified_directory_values": classified,
        "unlinked_header_values": unlinked,
        "summary": summary,
        "missing_scan_rows": missing,
        "limits": [
            "Only byte-pattern occurrences from the first 2 MiB are classified.",
            "A byte-pattern match is not proof that a field is a pointer or index.",
            "This does not establish checksums, hashes, signatures, or runtime semantics.",
            "No Forge bytes are modified."
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2) + "\\n", encoding="utf-8")
    print("STATUS:", result["status"])
    print("Directory entries:", len(entries), "| headers:", len(headers))
    for kind, s in summary.items():
        print(kind + ":", s)
    print("Unlinked headers with hits:",
          sum(x["hit_count"] > 0 for x in unlinked), "/", len(unlinked))
    print("Missing scan rows:", len(missing))
    for x in missing[:20]:
        print("MISSING:", x)
    print("Report:", OUT)
    print("Read-only; no Forge changes.")
    return 0 if not missing else 2

if __name__ == "__main__":
    raise SystemExit(main())
