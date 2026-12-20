#!/usr/bin/env python3
"""Audit actual French prefix field positions; distinguish arithmetic delta from byte span."""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "extracted" / "french_forge_resource_prefix_survey.json"
OUT = ROOT / "extracted" / "french_prefix_field_position_audit.json"


def all_positions(blob: bytes, needle: bytes) -> list[int]:
    out, start = [], 0
    while True:
        pos = blob.find(needle, start)
        if pos < 0:
            return out
        out.append(pos)
        start = pos + 1


def main() -> int:
    if not SOURCE.is_file():
        raise SystemExit(f"Missing French survey: {SOURCE}")
    survey = json.loads(SOURCE.read_text(encoding="utf-8"))
    rows = []
    for forge in survey.get("forge_files", []):
        for item in forge.get("resources", []):
            name = item.get("resource_name", "")
            if item.get("status") != "FRENCH_MARKER_FOUND" or not name.startswith("LocalizationPackage_French"):
                continue
            prefix = bytes.fromhex(item["prefix_0_123_hex"]) + bytes.fromhex(item["prefix_123_to_marker_hex"])
            marker = item["marker_positions_relative_to_payload_start"][0]
            nb = name.encode("ascii")
            anchors = all_positions(prefix, nb)
            if len(anchors) != 1:
                raise SystemExit(f"{name}: expected one name anchor, found {anchors}")
            ns = anchors[0]
            name_end = ns + len(nb)
            unknown_off = ns - 8
            name_len_off = ns - 4
            unknown = int.from_bytes(prefix[unknown_off:name_len_off], "little")
            name_len = int.from_bytes(prefix[name_len_off:ns], "little")
            resource_id_off = name_end + 2
            class_hash_after_id_off = resource_id_off + 4
            candidate_33_start = marker - 33
            overlap_start = max(candidate_33_start, ns)
            overlap_end = min(marker, name_end)
            name_overlap = max(0, overlap_end - overlap_start)
            rows.append({
                "resource": name,
                "prefix_bytes_before_marker": len(prefix),
                "unknown_u32_offset": unknown_off,
                "unknown_u32_value": unknown,
                "name_length_u32_offset": name_len_off,
                "name_length_value": name_len,
                "name_start": ns,
                "name_end_exclusive": name_end,
                "name_length_matches_ascii_bytes": name_len == len(nb),
                "resource_id_candidate_offset": resource_id_off,
                "resource_id_candidate_raw_hex": prefix[resource_id_off:resource_id_off+4].hex(),
                "class_hash_after_id_candidate_offset": class_hash_after_id_off,
                "marker_offset": marker,
                "unknown_field_to_marker_distance": marker - unknown_off,
                "candidate_33_byte_interval_start": candidate_33_start,
                "candidate_33_byte_interval_end_exclusive": marker,
                "candidate_33_interval_overlaps_resource_name_bytes": name_overlap > 0,
                "candidate_33_interval_name_overlap_bytes": name_overlap,
                "candidate_33_interval_starts_inside_resource_name": ns <= candidate_33_start < name_end,
                "unknown_field_is_inside_candidate_33_interval": candidate_33_start <= unknown_off < marker,
            })
    if len(rows) != 3:
        raise SystemExit(f"Expected 3 French resources, found {len(rows)}")
    result = {
        "status": "FRENCH_PREFIX_FIELD_POSITION_AUDIT_COMPLETE",
        "read_only": True,
        "resource_count": len(rows),
        "all_name_lengths_match": all(r["name_length_matches_ascii_bytes"] for r in rows),
        "all_candidate_33_intervals_overlap_name": all(r["candidate_33_interval_overlaps_resource_name_bytes"] for r in rows),
        "all_unknown_fields_outside_candidate_33_intervals": all(not r["unknown_field_is_inside_candidate_33_interval"] for r in rows),
        "resources": rows,
        "interpretation_limits": [
            "The +33 relation is arithmetic only; this audit does not call it a header size.",
            "The interval marker-33 .. marker is a positional comparison window, not an established structure.",
            "Only the three French-named resources are examined.",
            "No source files or game resources are modified.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", result["status"])
    for r in rows:
        print("\\nRESOURCE:", r["resource"])
        print(" unknown u32 offset/value:", r["unknown_u32_offset"], r["unknown_u32_value"])
        print(" name length offset/value:", r["name_length_u32_offset"], r["name_length_value"])
        print(" name span:", r["name_start"], "..", r["name_end_exclusive"]-1)
        print(" marker offset:", r["marker_offset"])
        print(" unknown field -> marker distance:", r["unknown_field_to_marker_distance"])
        print(" marker-33 interval:", r["candidate_33_byte_interval_start"], "..", r["marker_offset"]-1)
        print(" overlaps name bytes:", r["candidate_33_interval_name_overlap_bytes"])
        print(" unknown field inside interval:", r["unknown_field_is_inside_candidate_33_interval"])
    print("\\nAll name lengths match:", result["all_name_lengths_match"])
    print("All marker-33 intervals overlap resource names:", result["all_candidate_33_intervals_overlap_name"])
    print("All unknown fields outside marker-33 intervals:", result["all_unknown_fields_outside_candidate_33_intervals"])
    print("Report:", OUT)
    print("Read-only field-position audit complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
