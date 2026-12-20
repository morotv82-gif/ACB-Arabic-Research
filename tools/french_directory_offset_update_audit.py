#!/usr/bin/env python3
"""Read-only audit of projected Forge directory end-offset updates.

Cross-checks the validated directory correlation, offset-reference scan, and
replacement impact simulation. It does not write or patch DataPC.forge.
"""
from pathlib import Path
import json
import hashlib
import struct

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" /
        "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood")
FORGE = GAME / "DataPC.forge"
CORRELATION = ROOT / "extracted" / "french_forge_global_directory_correlation.json"
SCAN = ROOT / "extracted" / "french_forge_offset_reference_scan.json"
SIMULATION = ROOT / "extracted" / "french_subtitles_replacement_impact_simulation.json"
OUT = ROOT / "extracted" / "french_directory_offset_update_audit.json"
TARGET = "LocalizationPackage_French_Subtitles"

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def fail(message):
    raise SystemExit("ERROR: " + message)

def main():
    for p in (FORGE, CORRELATION, SCAN, SIMULATION):
        if not p.is_file():
            fail("missing required file: " + str(p))

    correlation = json.loads(CORRELATION.read_text(encoding="utf-8"))
    scan = json.loads(SCAN.read_text(encoding="utf-8"))
    sim = json.loads(SIMULATION.read_text(encoding="utf-8"))
    forge_sha = sha256(FORGE)

    if forge_sha != correlation.get("forge_sha256"):
        fail("Forge SHA does not match correlation report")
    if forge_sha != scan.get("forge_sha256"):
        fail("Forge SHA does not match offset scan")
    if scan.get("status") != "FRENCH_FORGE_OFFSET_REFERENCE_SCAN_COMPLETE":
        fail("offset scan status is not complete")
    if sim.get("status") != "FRENCH_SUBTITLES_REPLACEMENT_IMPACT_SIMULATION_COMPLETE":
        fail("replacement simulation status is not complete")
    if sim.get("source_report_forge_sha256") != forge_sha:
        fail("simulation was not based on this Forge")

    projected = sim.get("projected_resources", [])
    if len(projected) != len(correlation.get("validated_directory_entries", [])):
        fail("projected resource count differs from validated directory count")
    if not projected:
        fail("no projected resources")

    rows = scan.get("occurrence_rows", [])
    row_by_label = {}
    for row in rows:
        # The scan stores both endian interpretations for each label.
        # Keep only little-endian rows; otherwise the later big-endian row
        # overwrites the valid little-endian row in this label lookup.
        if row.get("kind") == "resource_end" and row.get("endian") == "little":
            for label in row.get("labels", []):
                row_by_label[label] = row

    patch_plan = []
    errors = []
    with FORGE.open("rb") as f:
        for item in projected:
            name = item["name"]
            label = name + ":end"
            row = row_by_label.get(label)
            if row is None:
                errors.append(name + ": missing resource_end scan row")
                continue
            hits = row.get("hits_in_first_2MiB", [])
            if row.get("endian") != "little" or len(hits) != 1:
                errors.append(name + ": expected exactly one little-endian hit, got " + str(hits))
                continue
            offset = hits[0]
            f.seek(offset)
            raw = f.read(4)
            if len(raw) != 4:
                errors.append(name + ": could not read 4-byte field")
                continue
            stored = struct.unpack("<I", raw)[0]
            if stored != item["original_end"]:
                errors.append(name + ": Forge field differs from original_end")
                continue
            new_value = item["projected_end"]
            if not 0 <= new_value <= 0xffffffff:
                errors.append(name + ": projected end exceeds UInt32")
                continue
            patch_plan.append({
                "resource": name,
                "forge_field_offset": offset,
                "endian": "little",
                "old_value": stored,
                "new_value": new_value,
                "delta": new_value - stored,
                "is_target": item["is_replacement_target"]
            })

    target_rows = [x for x in patch_plan if x["is_target"]]
    if len(target_rows) != 1:
        errors.append("expected exactly one target patch row")
    if len(patch_plan) != len(projected):
        errors.append("not every projected resource produced one verified patch row")

    expected_growth = sim.get("candidate_growth_bytes")
    target_indices = [i for i, p in enumerate(patch_plan) if p["is_target"]]
    if len(target_indices) == 1:
        target_index = target_indices[0]
        for i, p in enumerate(patch_plan):
            expected_delta = expected_growth if i >= target_index else 0
            if p["delta"] != expected_delta:
                errors.append(p["resource"] + ": projected delta mismatch")

    result = {
        "status": "FRENCH_DIRECTORY_OFFSET_UPDATE_AUDIT_COMPLETE" if not errors else "FRENCH_DIRECTORY_OFFSET_UPDATE_AUDIT_FAILED",
        "read_only": True,
        "forge_sha256": forge_sha,
        "resources_expected": len(projected),
        "resources_verified": len(patch_plan),
        "target_growth_bytes": expected_growth,
        "verified_patch_plan": patch_plan,
        "errors": errors,
        "limits": [
            "This verifies the observed 32-bit little-endian directory end-offset fields only.",
            "It does not establish or update hashes, checksums, signatures, or secondary indexes.",
            "It does not prove runtime acceptance of the replacement package.",
            "No Forge bytes are modified."
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", result["status"])
    print("Resources verified:", len(patch_plan), "/", len(projected))
    print("Target growth:", expected_growth, "bytes")
    print("Verified fields:", sum(1 for x in patch_plan if x["delta"] != 0), "require updated end offsets")
    print("Unchanged fields:", sum(1 for x in patch_plan if x["delta"] == 0))
    for e in errors:
        print("ERROR:", e)
    print("Report:", OUT)
    print("Read-only; no Forge changes.")
    return 0 if not errors else 2

if __name__ == "__main__":
    raise SystemExit(main())
