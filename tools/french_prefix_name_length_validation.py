#!/usr/bin/env python3
"""Validate candidate name-length field in French resource prefixes.

French-only, read-only. Tests whether the u32 LE value immediately before the
resource name equals the exact ASCII byte length of that name.
"""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "extracted" / "french_forge_resource_prefix_survey.json"
OUT = ROOT / "extracted" / "french_prefix_name_length_validation.json"
CLASS_HASH = bytes.fromhex("6f9c3c6e")


def find_all(data: bytes, needle: bytes) -> list[int]:
    found, start = [], 0
    while True:
        pos = data.find(needle, start)
        if pos < 0:
            return found
        found.append(pos)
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
            positions = find_all(prefix, name_bytes)
            if len(positions) != 1:
                raise SystemExit(f"Name anchor invalid for {name}: {positions}")
            ns = positions[0]
            if ns < 12 or prefix[ns-12:ns-8] != CLASS_HASH:
                raise SystemExit(f"Class-hash anchor invalid for {name}")

            candidate_raw = prefix[ns-4:ns]
            candidate_value = int.from_bytes(candidate_raw, "little")
            preceding_raw = prefix[ns-8:ns-4]
            preceding_value = int.from_bytes(preceding_raw, "little")
            rows.append({
                "resource": name,
                "name_start": ns,
                "ascii_name_byte_length": len(name_bytes),
                "candidate_length_field_offset": ns-4,
                "candidate_length_field_raw_hex": candidate_raw.hex(),
                "candidate_length_u32_le": candidate_value,
                "candidate_matches_ascii_byte_length": candidate_value == len(name_bytes),
                "preceding_unknown_u32_offset": ns-8,
                "preceding_unknown_u32_raw_hex": preceding_raw.hex(),
                "preceding_unknown_u32_le": preceding_value,
                "class_hash_offset": ns-12,
                "class_hash_hex": prefix[ns-12:ns-8].hex(),
                "exact_layout_window_hex": prefix[ns-12:ns].hex(),
            })

    if len(rows) != 3:
        raise SystemExit(f"Expected 3 French resources; found {len(rows)}")

    result = {
        "status": "FRENCH_PREFIX_NAME_LENGTH_VALIDATION_COMPLETE",
        "read_only": True,
        "resource_count": len(rows),
        "all_candidate_lengths_match": all(r["candidate_matches_ascii_byte_length"] for r in rows),
        "resources": rows,
        "interpretation_limits": [
            "The candidate is validated against the exact ASCII byte length of each French resource name.",
            "This establishes a strong name-length field candidate for these three resources, not necessarily every LocalizationPackage.",
            "The preceding u32 values remain unidentified.",
            "No non-French resource is inspected and no game data is modified.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", result["status"])
    for r in rows:
        print("\nRESOURCE:", r["resource"])
        print(" exact name bytes:", r["ascii_name_byte_length"])
        print(" candidate field:", r["candidate_length_field_raw_hex"],
              "=>", r["candidate_length_u32_le"])
        print(" matches name byte length:", r["candidate_matches_ascii_byte_length"])
        print(" preceding unknown u32:", r["preceding_unknown_u32_raw_hex"],
              "=>", r["preceding_unknown_u32_le"])
        print(" layout window:", r["exact_layout_window_hex"])
    print("\nALL CANDIDATE LENGTHS MATCH:", result["all_candidate_lengths_match"])
    print("Report:", OUT)
    print("Read-only French name-length validation complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
