#!/usr/bin/env python3
"""Validate anchored French package-prefix fields without assigning unknown semantics."""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "extracted" / "french_forge_resource_prefix_survey.json"
OUT = ROOT / "extracted" / "french_prefix_anchored_layout_audit.json"
CLASS_HASH = bytes.fromhex("6f9c3c6e")
RESOURCE_ID_PREFIX = bytes.fromhex("0001")


def find_all(blob: bytes, needle: bytes) -> list[int]:
    positions, start = [], 0
    while True:
        pos = blob.find(needle, start)
        if pos < 0:
            return positions
        positions.append(pos)
        start = pos + 1


def main() -> int:
    if not SOURCE.is_file():
        raise SystemExit(f"Missing French-only survey: {SOURCE}")
    survey = json.loads(SOURCE.read_text(encoding="utf-8"))
    rows = []
    for forge in survey.get("forge_files", []):
        for item in forge.get("resources", []):
            name = item.get("resource_name", "")
            if item.get("status") != "FRENCH_MARKER_FOUND" or not name.startswith("LocalizationPackage_French"):
                continue
            prefix = bytes.fromhex(item["prefix_0_123_hex"]) + bytes.fromhex(item["prefix_123_to_marker_hex"])
            name_bytes = name.encode("ascii")
            anchors = find_all(prefix, name_bytes)
            if len(anchors) != 1:
                raise SystemExit(f"{name}: expected unique name anchor, got {anchors}")
            ns = anchors[0]
            ne = ns + len(name_bytes)
            if ns < 12 or ne + 12 > len(prefix):
                raise SystemExit(f"{name}: prefix too short for anchored field checks")
            pre_hash = prefix[ns-12:ns-8]
            unknown_raw = prefix[ns-8:ns-4]
            name_len_raw = prefix[ns-4:ns]
            after_name_prefix = prefix[ne:ne+2]
            rid_raw = prefix[ne+2:ne+6]
            post_hash = prefix[ne+6:ne+10]
            marker = item["marker_positions_relative_to_payload_start"][0]
            forge_rid_raw = bytes.fromhex(item["resource_header_candidate_id_raw_hex"])
            rows.append({
                "resource": name,
                "prefix_length_before_marker": len(prefix),
                "name_start": ns,
                "name_end_exclusive": ne,
                "pre_name_class_hash_offset": ns-12,
                "pre_name_class_hash_raw_hex": pre_hash.hex(),
                "pre_name_class_hash_matches_6e3c9c6f": pre_hash == CLASS_HASH,
                "unknown_u32_offset": ns-8,
                "unknown_u32_raw_hex": unknown_raw.hex(),
                "unknown_u32_le": int.from_bytes(unknown_raw, "little"),
                "name_length_offset": ns-4,
                "name_length_raw_hex": name_len_raw.hex(),
                "name_length_le": int.from_bytes(name_len_raw, "little"),
                "name_length_matches_ascii_bytes": int.from_bytes(name_len_raw, "little") == len(name_bytes),
                "resource_name_ascii_hex": name_bytes.hex(),
                "post_name_two_byte_candidate_offset": ne,
                "post_name_two_byte_candidate_raw_hex": after_name_prefix.hex(),
                "post_name_two_byte_candidate_matches_0001": after_name_prefix == RESOURCE_ID_PREFIX,
                "resource_id_candidate_offset": ne+2,
                "resource_id_candidate_raw_hex": rid_raw.hex(),
                "resource_id_candidate_le": int.from_bytes(rid_raw, "little"),
                "resource_id_matches_forge_header_candidate": rid_raw == forge_rid_raw,
                "post_id_class_hash_offset": ne+6,
                "post_id_class_hash_raw_hex": post_hash.hex(),
                "post_id_class_hash_matches_6e3c9c6f": post_hash == CLASS_HASH,
                "bytes_after_post_id_hash_until_marker": marker-(ne+10),
                "post_hash_to_marker_opaque_hex": prefix[ne+10:marker].hex(),
                "forge_resource_offset": item["resource_offset"],
                "forge_header_candidate_id_offset": item["resource_header_candidate_id_offset"],
            })
    if len(rows) != 3:
        raise SystemExit(f"Expected 3 French resources; found {len(rows)}")
    checks = {
        "all_pre_name_hashes_match": all(r["pre_name_class_hash_matches_6e3c9c6f"] for r in rows),
        "all_name_lengths_match": all(r["name_length_matches_ascii_bytes"] for r in rows),
        "all_post_name_prefixes_match_0001": all(r["post_name_two_byte_candidate_matches_0001"] for r in rows),
        "all_resource_ids_match_forge_headers": all(r["resource_id_matches_forge_header_candidate"] for r in rows),
        "all_post_id_hashes_match": all(r["post_id_class_hash_matches_6e3c9c6f"] for r in rows),
    }
    result = {
        "status": "FRENCH_PREFIX_ANCHORED_LAYOUT_AUDIT_COMPLETE",
        "read_only": True,
        "resource_count": len(rows),
        "checks": checks,
        "all_anchored_checks_pass": all(checks.values()),
        "resources": rows,
        "interpretation_limits": [
            "The 4-byte class-hash patterns are byte-validated; the audit does not infer broader semantics beyond the observed matching hash value.",
            "The 2-byte 0001 sequence is a repeated byte pattern, not a proven field definition.",
            "The 4-byte resource ID is validated by exact equality with the corresponding Forge-header candidate.",
            "The u32 before the name remains semantically unknown.",
            "Bytes after the second hash and before the marker remain opaque.",
            "Only the three French-named resources are included; no other language resources are inspected.",
            "No game or Forge files are modified.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", result["status"])
    for r in rows:
        print("\\nRESOURCE:", r["resource"])
        print(" pre-name hash:", r["pre_name_class_hash_raw_hex"], r["pre_name_class_hash_matches_6e3c9c6f"])
        print(" unknown u32:", r["unknown_u32_raw_hex"], "=>", r["unknown_u32_le"], "(meaning unknown)")
        print(" name length:", r["name_length_le"], "| valid:", r["name_length_matches_ascii_bytes"])
        print(" name:", r["name_start"], "..", r["name_end_exclusive"]-1)
        print(" post-name bytes:", r["post_name_two_byte_candidate_raw_hex"], r["post_name_two_byte_candidate_matches_0001"])
        print(" resource ID:", r["resource_id_candidate_raw_hex"], "| Forge match:", r["resource_id_matches_forge_header_candidate"])
        print(" post-ID hash:", r["post_id_class_hash_raw_hex"], r["post_id_class_hash_matches_6e3c9c6f"])
        print(" opaque bytes after hash to marker:", r["bytes_after_post_id_hash_until_marker"])
    print("\\nCHECKS:")
    for key, value in checks.items():
        print(key + ":", value)
    print("ALL ANCHORED CHECKS PASS:", result["all_anchored_checks_pass"])
    print("Report:", OUT)
    print("Read-only anchored-layout audit complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
