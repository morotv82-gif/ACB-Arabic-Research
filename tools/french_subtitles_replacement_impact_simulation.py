#!/usr/bin/env python3
"""Read-only simulation of replacing French subtitles in the LocalizationPackage chain.

Consumes the prior global-correlation JSON and the compressed Arabic candidate.
Checks adjacency of all validated resources, identifies unlinked headers, and
calculates projected start/end offsets after a same-position replacement.
Does not modify DataPC.forge or the candidate.
"""
from pathlib import Path
import json, hashlib

ROOT = Path.home() / "ACB_AR_WORK"
REPORT = ROOT / "extracted" / "french_forge_global_directory_correlation.json"
CANDIDATE = ROOT / "roundtrip_tests" / "Arabic_Translation_Compressed_Candidate.bin"
OUT = ROOT / "extracted" / "french_subtitles_replacement_impact_simulation.json"
TARGET = "LocalizationPackage_French_Subtitles"
ENTRY_SIZE_FIELD_EXTRA = 4
RESOURCE_SPAN_EXTRA = 444
DIRECTORY_SPAN_ADJUSTMENT = 440

def main():
    if not REPORT.is_file():
        raise SystemExit("ERROR: missing prior correlation report: " + str(REPORT))
    if not CANDIDATE.is_file():
        raise SystemExit("ERROR: missing Arabic candidate: " + str(CANDIDATE))
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    candidate = CANDIDATE.read_bytes()
    entries = sorted(report.get("validated_directory_entries", []),
                     key=lambda x: x["resource_start"])
    headers = report.get("resource_headers", [])
    if not entries:
        raise SystemExit("ERROR: no validated directory entries in prior report")
    targets = [x for x in entries if x["name"] == TARGET]
    if len(targets) != 1:
        raise SystemExit("ERROR: expected exactly one validated target entry")
    target = targets[0]
    # The directory size field is observed to be package bytes + 4.
    old_package_bytes = target["directory_size_field"] - ENTRY_SIZE_FIELD_EXTRA
    old_span = target["resource_span_bytes"]
    old_span_overhead = old_span - old_package_bytes
    growth = len(candidate) - old_package_bytes
    if old_span_overhead != RESOURCE_SPAN_EXTRA:
        raise SystemExit("ERROR: target resource span overhead differs from observed 444 bytes")
    target_index = entries.index(target)
    projected = []
    chain_gaps = []
    for i, item in enumerate(entries):
        start = item["resource_start"]
        end = item["directory_end_offset"]
        expected_span = (item["directory_size_field"] + DIRECTORY_SPAN_ADJUSTMENT)
        span_ok = end - start == expected_span
        shift = growth if i >= target_index else 0
        projected.append({
            "name": item["name"],
            "directory_entry_offset": item["directory_entry_offset"],
            "original_start": start,
            "original_end": end,
            "original_size_field": item["directory_size_field"],
            "original_span": end-start,
            "span_formula_matches": span_ok,
            "projected_start": start + shift,
            "projected_end": end + shift,
            "projected_size_field": len(candidate)+ENTRY_SIZE_FIELD_EXTRA if i == target_index else item["directory_size_field"],
            "shift_bytes": shift,
            "is_replacement_target": i == target_index
        })
        if not span_ok:
            chain_gaps.append({"type":"span_formula_mismatch","name":item["name"]})
        if i > 0:
            prev = entries[i-1]
            delta = start - prev["directory_end_offset"]
            if delta != 0:
                chain_gaps.append({
                    "type":"non_contiguous_chain",
                    "previous":prev["name"],"current":item["name"],
                    "gap_or_overlap_bytes":delta
                })
    # Identify header names with no matched directory entry.
    linked_keys = {(x["name"], x["resource_start"]) for x in entries}
    unlinked = [h for h in headers if (h["name"], h["start"]) not in linked_keys]
    target_row = projected[target_index]
    result = {
        "status":"FRENCH_SUBTITLES_REPLACEMENT_IMPACT_SIMULATION_COMPLETE",
        "read_only":True,
        "source_report_forge_sha256":report.get("forge_sha256"),
        "candidate_bytes":len(candidate),
        "candidate_sha256":hashlib.sha256(candidate).hexdigest(),
        "validated_resource_entries":len(entries),
        "resource_headers_detected":len(headers),
        "unlinked_resource_headers":unlinked,
        "target":TARGET,
        "target_original_package_bytes":old_package_bytes,
        "target_original_span_bytes":old_span,
        "target_span_overhead":old_span_overhead,
        "candidate_growth_bytes":growth,
        "target_new_size_field":len(candidate)+ENTRY_SIZE_FIELD_EXTRA,
        "target_new_end_offset":target["directory_end_offset"]+growth,
        "projected_resources":projected,
        "entries_before_or_at_target":target_index+1,
        "entries_after_target":len(entries)-target_index-1,
        "chain_anomalies":chain_gaps,
        "important_limits":[
            "This is a mathematical projection, not a Forge writer.",
            "Directory span check uses observed equation: resource span = directory size field + 440.",
            "It assumes the observed 16-byte directory entries store absolute end offsets.",
            "It assumes the 444-byte resource span overhead remains unchanged for the candidate.",
            "It does not locate or update other absolute offsets, hashes, checksums, signatures, or secondary indexes.",
            "It does not prove the game accepts a 5-table LocalizationPackage."
        ]
    }
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print("STATUS:",result["status"])
    print("Validated entries:",len(entries),"| headers:",len(headers),"| unlinked:",len(unlinked))
    print("Target old package:",old_package_bytes,"| candidate:",len(candidate),"| growth:",growth)
    print("Target new size field:",result["target_new_size_field"],"| new end:",result["target_new_end_offset"])
    print("Entries after target needing projected shift:",result["entries_after_target"])
    print("Chain anomalies:",len(chain_gaps))
    for a in chain_gaps[:20]: print("ANOMALY:",a)
    for h in unlinked: print("UNLINKED:",h["name"],"| start:",h["start"],"| ID:",h["id_hex"])
    for p in projected[target_index:]:
        print("IMPACT:",p["name"],"| old:",p["original_start"],"->",p["original_end"],
              "| new:",p["projected_start"],"->",p["projected_end"],"| shift:",p["shift_bytes"])
    print("Report:",OUT)
    print("Read-only; no Forge changes.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
