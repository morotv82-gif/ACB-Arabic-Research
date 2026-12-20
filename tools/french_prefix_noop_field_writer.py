#!/usr/bin/env python3
"""Field-regenerate the anchored French package prefix and require exact identity.

This is a prefix-only no-op test for the three French-named resources.
It does not rebuild the indexed payload or Forge resource, and it never edits
the source game files. Unknown u32 and opaque trailing bytes are preserved.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SURVEY = ROOT / "extracted" / "french_forge_resource_prefix_survey.json"
AUDIT = ROOT / "extracted" / "french_prefix_anchored_layout_audit.json"
OUT = ROOT / "roundtrip_tests" / "french_prefix_noop_field_writer.json"
CLASS_HASH = bytes.fromhex("6f9c3c6e")
POST_NAME_PATTERN = bytes.fromhex("0001")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def find_all(blob: bytes, needle: bytes) -> list[int]:
    out, start = [], 0
    while True:
        pos = blob.find(needle, start)
        if pos < 0:
            return out
        out.append(pos)
        start = pos + 1


def main() -> int:
    for p in (SURVEY, AUDIT):
        if not p.is_file():
            raise SystemExit(f"Missing prerequisite report: {p}")
    survey = json.loads(SURVEY.read_text(encoding="utf-8"))
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    if audit.get("status") != "FRENCH_PREFIX_ANCHORED_LAYOUT_AUDIT_COMPLETE" or not audit.get("all_anchored_checks_pass"):
        raise SystemExit("Anchored layout audit is not fully passed; refusing prefix reconstruction.")

    resources = []
    for forge in survey.get("forge_files", []):
        for item in forge.get("resources", []):
            if item.get("status") == "FRENCH_MARKER_FOUND" and item.get("resource_name", "").startswith("LocalizationPackage_French"):
                resources.append(item)
    if len(resources) != 3 or audit.get("resource_count") != 3:
        raise SystemExit(f"Expected exactly 3 French resources; found {len(resources)}")

    audit_by_name = {r["resource"]: r for r in audit["resources"]}
    results = []
    for item in resources:
        name = item["resource_name"]
        if name not in audit_by_name:
            raise SystemExit(f"Missing anchored audit row for {name}")
        row = audit_by_name[name]
        original = bytes.fromhex(item["prefix_0_123_hex"]) + bytes.fromhex(item["prefix_123_to_marker_hex"])
        ns = row["name_start"]
        ne = row["name_end_exclusive"]
        if len(original) != item["package_prefix_bytes"]:
            raise SystemExit(f"{name}: source prefix length mismatch")
        name_bytes = name.encode("ascii")
        if original[ns:ne] != name_bytes:
            raise SystemExit(f"{name}: resource-name bytes differ from anchor")
        # Preserve every byte before the anchored fields, the unknown u32,
        # the observed 0001 pattern, the post-ID hash, and opaque trailing bytes.
        leading = original[:ns-12]
        unknown_u32_raw = original[ns-8:ns-4]
        post_name_pattern = original[ne:ne+2]
        opaque_tail = original[ne+10:]
        forge_resource_id_raw = bytes.fromhex(item["resource_header_candidate_id_raw_hex"])
        regenerated = (
            leading
            + CLASS_HASH
            + unknown_u32_raw
            + len(name_bytes).to_bytes(4, "little")
            + name_bytes
            + post_name_pattern
            + forge_resource_id_raw
            + CLASS_HASH
            + opaque_tail
        )
        identical = regenerated == original
        results.append({
            "resource": name,
            "source_prefix_bytes": len(original),
            "output_prefix_bytes": len(regenerated),
            "source_sha256": sha(original),
            "output_sha256": sha(regenerated),
            "byte_identical": identical,
            "preserved_unknown_u32_raw_hex": unknown_u32_raw.hex(),
            "preserved_post_name_pattern_raw_hex": post_name_pattern.hex(),
            "resource_id_from_forge_header_raw_hex": forge_resource_id_raw.hex(),
            "preserved_opaque_tail_bytes": len(opaque_tail),
            "preserved_opaque_tail_sha256": sha(opaque_tail),
        })
        if not identical:
            mismatch = next(i for i, (a, b) in enumerate(zip(original, regenerated)) if a != b) if len(original) == len(regenerated) else min(len(original), len(regenerated))
            raise SystemExit(f"{name}: NO-OP PREFIX REBUILD MISMATCH at byte {mismatch}")

    result = {
        "status": "FRENCH_PREFIX_NOOP_FIELD_WRITE_VERIFIED",
        "read_only_source": True,
        "resource_count": len(results),
        "all_prefixes_byte_identical": all(r["byte_identical"] for r in results),
        "scope": "Prefix-only field regeneration; no indexed payload or Forge resource reconstruction.",
        "resources": results,
        "limitations": [
            "This proves only that the anchored prefix fields can be regenerated to the original bytes for these three French resources.",
            "The unknown u32, 0001 pattern, leading bytes, and opaque tail are preserved from source.",
            "The resource ID is sourced from the corresponding Forge-header candidate already validated by exact equality.",
            "This does not validate changed names, changed resource IDs, changed payload lengths, or game acceptance.",
            "No game files, Forge files, extracted BIN files, or CSV files are modified.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", result["status"])
    for r in results:
        print("\\nRESOURCE:", r["resource"])
        print(" bytes:", r["source_prefix_bytes"], "=>", r["output_prefix_bytes"])
        print(" SHA-256 identical:", r["source_sha256"] == r["output_sha256"])
        print(" BYTE_IDENTICAL:", r["byte_identical"])
        print(" unknown u32 preserved:", r["preserved_unknown_u32_raw_hex"])
        print(" opaque tail preserved:", r["preserved_opaque_tail_bytes"], "bytes")
    print("\\nALL PREFIXES BYTE-IDENTICAL:", result["all_prefixes_byte_identical"])
    print("Report:", OUT)
    print("Prefix-only no-op field write complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
