#!/usr/bin/env python3
"""Read-only validation of the 16-byte Forge directory entry arithmetic."""
from pathlib import Path
import json, hashlib

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" /
        "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood")
FORGE = GAME / "DataPC.forge"
CANDIDATE = ROOT / "roundtrip_tests" / "Arabic_Translation_Compressed_Candidate.bin"
OUT = ROOT / "extracted" / "french_forge_directory_entry_validation.json"
# Exact entries observed in the previous read-only dump.
TARGETS = [
    {"name": "LocalizationPackage_French_Subtitles", "entry_offset": 1686,
     "id": "eee06c17", "resource_start": 43381208},
    {"name": "LocalizationPackage_French", "entry_offset": 1814,
     "id": "f6e06c17", "resource_start": 44611430},
    {"name": "LocalizationPackage_French(France)_EManual", "entry_offset": 2214,
     "id": "05cab0e4", "resource_start": 49660548},
]
FIXED_OVERHEAD = 440
DIRECTORY_ENTRY_SIZE = 16

def u32(b, i):
    return int.from_bytes(b[i:i+4], "little")

def main():
    if not FORGE.is_file():
        raise SystemExit("ERROR: DataPC.forge not found: " + str(FORGE))
    raw = FORGE.read_bytes()
    rows, errors = [], []
    for t in TARGETS:
        off = t["entry_offset"]
        rec = raw[off:off+DIRECTORY_ENTRY_SIZE]
        if len(rec) != DIRECTORY_ENTRY_SIZE:
            errors.append(t["name"] + ": truncated directory entry")
            continue
        rid = rec[:4].hex()
        stored_size = u32(rec, 4)
        stored_end = u32(rec, 8)
        reserved = u32(rec, 12)
        derived_start = stored_end - (stored_size + FIXED_OVERHEAD)
        rows.append({
            "name": t["name"], "entry_offset": off,
            "expected_id": t["id"], "actual_id": rid,
            "stored_size": stored_size, "stored_end_offset": stored_end,
            "reserved_u32": reserved, "derived_start": derived_start,
            "known_resource_start": t["resource_start"],
            "id_matches": rid == t["id"],
            "start_matches": derived_start == t["resource_start"],
            "formula": "resource_start = stored_end - (stored_size + 440)"
        })
        if rid != t["id"] or derived_start != t["resource_start"]:
            errors.append(t["name"] + ": ID or start arithmetic mismatch")
    candidate_info = {"exists": CANDIDATE.is_file()}
    if CANDIDATE.is_file():
        candidate = CANDIDATE.read_bytes()
        old = rows[0]
        old_span = old["stored_end_offset"] - old["known_resource_start"]
        # The observed directory size field is package_bytes + 4.
        # Therefore the physical resource span is package_bytes + 444,
        # while the directory equation remains end - (size_field + 440).
        old_bin_size = old["stored_size"] - 4
        observed_span_overhead = old_span - old_bin_size
        growth = len(candidate) - old_bin_size
        new_directory_size = len(candidate) + 4
        new_end = old["stored_end_offset"] + growth
        candidate_info.update({
            "candidate_bytes": len(candidate),
            "candidate_sha256": hashlib.sha256(candidate).hexdigest(),
            "original_forge_resource_span": old_span,
            "derived_original_package_bytes": old_bin_size,
            "observed_resource_span_overhead": observed_span_overhead,
            "directory_size_field_minus_package_bytes": old["stored_size"] - old_bin_size,
            "candidate_growth_bytes": growth,
            "proposed_directory_size_field": new_directory_size,
            "proposed_directory_end_offset": new_end,
            "proposed_resource_start_if_replaced_in_place": old["known_resource_start"],
            "arithmetic_check": new_end - (new_directory_size + FIXED_OVERHEAD) == old["known_resource_start"],
            "physical_span_check": new_end - old["known_resource_start"] == len(candidate) + observed_span_overhead
        })
    result = {
        "status": "FRENCH_FORGE_DIRECTORY_ENTRY_VALIDATION_COMPLETE" if not errors else "VALIDATION_ERRORS",
        "forge_bytes": len(raw),
        "forge_sha256": hashlib.sha256(raw).hexdigest(),
        "fixed_overhead_hypothesis": FIXED_OVERHEAD,
        "directory_entry_size": DIRECTORY_ENTRY_SIZE,
        "validated_entries": rows,
        "candidate_replacement_calculation": candidate_info,
        "errors": errors,
        "read_only": True,
        "limits": [
            "The arithmetic is validated only for the three observed entries.",
            "The meaning of each field remains a structural inference, not a documented format specification.",
            "No directory entries, Forge bytes, or game files are modified.",
            "This does not yet establish how to relocate following resources or update every affected offset."
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", result["status"])
    for r in rows:
        print(r["name"], "| ID:", r["actual_id"], "| size:", r["stored_size"],
              "| end:", r["stored_end_offset"], "| derived start:", r["derived_start"],
              "| expected:", r["known_resource_start"],
              "| MATCH:", r["id_matches"] and r["start_matches"])
    if candidate_info.get("exists"):
        for k, v in candidate_info.items():
            print("CANDIDATE", k, ":", v)
    else:
        print("CANDIDATE MISSING:", CANDIDATE)
    if errors:
        print("ERRORS:", errors)
    print("Report:", OUT)
    print("Read-only; no Forge changes.")
    return 0 if not errors else 2

if __name__ == "__main__":
    raise SystemExit(main())
