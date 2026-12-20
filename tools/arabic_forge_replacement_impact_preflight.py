#!/usr/bin/env python3
"""Read-only replacement impact simulation bound to the audited compressed Arabic candidate.
Requires a passing independent candidate audit and matching SHA-256. No Forge writes.
"""
from pathlib import Path
import json, hashlib

ROOT = Path.home() / "ACB_AR_WORK"
REPORT = ROOT / "extracted" / "french_forge_global_directory_correlation.json"
CANDIDATE = ROOT / "roundtrip_tests" / "Arabic_Translation_Compressed_Candidate.bin"
AUDIT = ROOT / "roundtrip_tests" / "Arabic_Candidate_Field_Audit.json"
OUT = ROOT / "extracted" / "arabic_forge_replacement_impact_preflight.json"
TARGET = "LocalizationPackage_French_Subtitles"
ENTRY_SIZE_FIELD_EXTRA = 4
RESOURCE_SPAN_EXTRA = 444
DIRECTORY_SPAN_ADJUSTMENT = 440

def main():
    if not REPORT.is_file():
        raise SystemExit("ERROR: missing prior correlation report: " + str(REPORT))
    if not CANDIDATE.is_file():
        raise SystemExit("ERROR: missing compressed Arabic candidate: " + str(CANDIDATE))
    if not AUDIT.is_file():
        raise SystemExit("ERROR: missing passing independent candidate audit: " + str(AUDIT))
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    candidate = CANDIDATE.read_bytes()
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    candidate_sha = hashlib.sha256(candidate).hexdigest()
    if audit.get("status") != "ARABIC_CANDIDATE_FIELD_AUDIT_PASSED":
        raise SystemExit("ERROR: independent candidate audit is not passing")
    if audit.get("candidate_sha256") != candidate_sha or audit.get("candidate_bytes") != len(candidate):
        raise SystemExit("ERROR: candidate does not match audited SHA-256/size")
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
        start_shift = growth if i > target_index else 0
        end_shift = growth if i >= target_index else 0
        projected.append({
            "name": item["name"],
            "directory_entry_offset": item["directory_entry_offset"],
            "original_start": start,
            "original_end": end,
            "original_size_field": item["directory_size_field"],
            "original_span": end-start,
            "span_formula_matches": span_ok,
            "projected_start": start + start_shift,
            "projected_end": end + end_shift,
            "projected_size_field": len(candidate)+ENTRY_SIZE_FIELD_EXTRA if i == target_index else item["directory_size_field"],
            "start_shift_bytes": start_shift,
            "end_shift_bytes": end_shift,
            "is_replacement_target": i == target_index
        })
        if not span_ok:
            chain_gaps.append({"type":"span_formula_mismatch","name":item["name"]})
        if i > 0:
            prev = entries[i-1]
            delta = start - prev["directory_end_offset"]
            if delta != 0:
                intervening = [h for h in headers if prev["directory_end_offset"] <= h["start"] < start]
                if intervening:
                    chain_gaps.append({
                        "type":"gap_explained_by_unlinked_resource_header",
                        "previous":prev["name"],"current":item["name"],
                        "gap_bytes":delta,
                        "intervening_headers":[{"name":h["name"],"start":h["start"],"id_hex":h["id_hex"]} for h in intervening]
                    })
                else:
                    chain_gaps.append({
                        "type":"unexplained_non_contiguous_chain",
                        "previous":prev["name"],"current":item["name"],
                        "gap_or_overlap_bytes":delta
                    })
    # Identify unmatched headers and project their positions as well.
    linked_keys = {(x["name"], x["resource_start"]) for x in entries}
    unlinked = []
    for h in headers:
        if (h["name"], h["start"]) not in linked_keys:
            h2 = dict(h)
            h2["projected_start"] = h["start"] + (growth if h["start"] > target["resource_start"] else 0)
            h2["shift_bytes"] = h2["projected_start"] - h["start"]
            unlinked.append(h2)
    target_row = projected[target_index]
    result = {
        "status":"ARABIC_FORGE_REPLACEMENT_IMPACT_PREFLIGHT_COMPLETE",
        "candidate_audit_status":audit.get("status"),
        "candidate_audit_sha256":audit.get("candidate_sha256"),
        "read_only":True,
        "source_report_forge_sha256":report.get("forge_sha256"),
        "candidate_bytes":len(candidate),
        "candidate_sha256":candidate_sha,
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
            "This preflight is bound to the independently audited compressed Arabic candidate SHA-256.",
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
    print("Candidate audit:",result["candidate_audit_status"],"| SHA:",candidate_sha)
    print("Validated entries:",len(entries),"| headers:",len(headers),"| unlinked:",len(unlinked))
    print("Target old package:",old_package_bytes,"| candidate:",len(candidate),"| growth:",growth)
    print("Target new size field:",result["target_new_size_field"],"| new end:",result["target_new_end_offset"])
    print("Entries after target needing projected shift:",result["entries_after_target"])
    print("Chain anomalies:",len(chain_gaps))
    for a in chain_gaps[:20]: print("ANOMALY:",a)
    for h in unlinked: print("UNLINKED:",h["name"],"| old:",h["start"],"| projected:",h["projected_start"],"| shift:",h["shift_bytes"],"| ID:",h["id_hex"])
    for p in projected[target_index:]:
        print("IMPACT:",p["name"],"| old:",p["original_start"],"->",p["original_end"],
              "| new:",p["projected_start"],"->",p["projected_end"],
              "| start shift:",p["start_shift_bytes"],"| end shift:",p["end_shift_bytes"])
    print("Report:",OUT)
    print("Read-only; no Forge changes.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
