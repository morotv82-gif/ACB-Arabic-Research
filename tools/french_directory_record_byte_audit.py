#!/usr/bin/env python3
"""Read-only byte-level audit of the observed 16-byte Forge directory records."""
from pathlib import Path
import json, hashlib, struct

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" /
        "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood")
FORGE = GAME / "DataPC.forge"
CORR = ROOT / "extracted" / "french_forge_global_directory_correlation.json"
SIM = ROOT / "extracted" / "french_subtitles_replacement_impact_simulation.json"
OUT = ROOT / "extracted" / "french_directory_record_byte_audit.json"
RECORD_SIZE = 16
SPAN_OVERHEAD = 440

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()

def main():
    for p in (FORGE, CORR, SIM):
        if not p.is_file():
            raise SystemExit("ERROR: missing " + str(p))
    corr = json.loads(CORR.read_text(encoding="utf-8"))
    sim = json.loads(SIM.read_text(encoding="utf-8"))
    digest = sha256(FORGE)
    if digest != corr.get("forge_sha256") or digest != sim.get("source_report_forge_sha256"):
        raise SystemExit("ERROR: source Forge SHA mismatch")
    entries = corr.get("validated_directory_entries", [])
    projected = {x["name"]: x for x in sim.get("projected_resources", [])}
    if not entries or len(projected) != len(entries):
        raise SystemExit("ERROR: directory/simulation record count mismatch")

    errors, records, patch_plan = [], [], []
    seen_offsets = set()
    with FORGE.open("rb") as f:
        for e in entries:
            name = e["name"]
            off = e["directory_entry_offset"]
            if off in seen_offsets:
                errors.append(name + ": duplicate directory record offset")
                continue
            seen_offsets.add(off)
            f.seek(off)
            raw = f.read(RECORD_SIZE)
            if len(raw) != RECORD_SIZE:
                errors.append(name + ": truncated 16-byte directory record")
                continue
            rid = raw[0:4]
            size, end, reserved = struct.unpack("<III", raw[4:16])
            checks = {
                "id_matches": rid.hex() == e["resource_id_hex"],
                "size_matches": size == e["directory_size_field"],
                "end_matches": end == e["directory_end_offset"],
                "reserved_matches": reserved == e["reserved_u32"],
                "derived_start_matches": end - (size + SPAN_OVERHEAD) == e["resource_start"]
            }
            if not all(checks.values()):
                errors.append(name + ": raw record mismatch " + str(checks))
            p = projected.get(name)
            if p is None:
                errors.append(name + ": no projected simulation row")
                continue
            if p["original_end"] != end or p["original_size_field"] != size:
                errors.append(name + ": simulation original values disagree with raw record")
                continue
            new_size = p["projected_size_field"]
            new_end = p["projected_end"]
            if p["is_replacement_target"]:
                patch_plan.append({"resource": name, "field": "size", "offset": off+4,
                                   "old": size, "new": new_size, "delta": new_size-size})
            patch_plan.append({"resource": name, "field": "end", "offset": off+8,
                               "old": end, "new": new_end, "delta": new_end-end})
            records.append({"resource": name, "record_offset": off,
                            "raw_hex": raw.hex(), "resource_id_hex": rid.hex(),
                            "size": size, "end": end, "reserved": reserved,
                            "checks": checks})

    sorted_offsets = sorted(seen_offsets)
    for a, b in zip(sorted_offsets, sorted_offsets[1:]):
        if b-a < RECORD_SIZE:
            errors.append("overlapping directory records at " + str(a) + " and " + str(b))

    expected_end_updates = sum(1 for x in patch_plan if x["field"] == "end" and x["delta"] != 0)
    expected_size_updates = sum(1 for x in patch_plan if x["field"] == "size" and x["delta"] != 0)
    result = {
        "status": "FRENCH_DIRECTORY_RECORD_BYTE_AUDIT_COMPLETE" if not errors else "FRENCH_DIRECTORY_RECORD_BYTE_AUDIT_FAILED",
        "read_only": True, "forge_sha256": digest,
        "records_verified": len(records), "records_expected": len(entries),
        "planned_field_updates": patch_plan,
        "end_fields_requiring_update": expected_end_updates,
        "size_fields_requiring_update": expected_size_updates,
        "records": records, "errors": errors,
        "interpretation": [
            "The directory_entry_offset is the location of a record, not necessarily a stored pointer value.",
            "Each observed record is checked as 4 raw ID bytes followed by three little-endian UInt32 fields.",
            "The patch plan is a projection only; no bytes are written."
        ],
        "limits": [
            "Observed byte layout and arithmetic are empirical, not an official format specification.",
            "This does not validate checksums, hashes, signatures, or secondary indexes.",
            "This does not prove game runtime acceptance or Arabic glyph/RTL rendering."
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", result["status"])
    print("Directory records verified:", len(records), "/", len(entries))
    print("End fields requiring update:", expected_end_updates)
    print("Size fields requiring update:", expected_size_updates)
    print("Projected field writes:", len(patch_plan))
    for e in errors: print("ERROR:", e)
    print("Report:", OUT)
    print("Read-only; no Forge changes.")
    return 0 if not errors and len(records) == len(entries) else 2

if __name__ == "__main__":
    raise SystemExit(main())
