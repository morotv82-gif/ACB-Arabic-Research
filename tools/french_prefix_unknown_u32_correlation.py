#!/usr/bin/env python3
"""Correlate the unknown u32 before French resource-name lengths.

Reads only the French-only Forge survey JSON. It reports exact-byte matches
inside each corresponding 444-byte Forge resource header and compares the
candidate value with the embedded length immediately after the package marker.
No field semantics are assumed.
"""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "extracted" / "french_forge_resource_prefix_survey.json"
OUT = ROOT / "extracted" / "french_prefix_unknown_u32_correlation.json"


def main() -> int:
    if not SOURCE.is_file():
        raise SystemExit(f"Missing survey: {SOURCE}")
    survey = json.loads(SOURCE.read_text(encoding="utf-8"))
    rows = []
    for forge in survey.get("forge_files", []):
        for item in forge.get("resources", []):
            name = item.get("resource_name", "")
            if item.get("status") != "FRENCH_MARKER_FOUND" or not name.startswith("LocalizationPackage_French"):
                continue
            raw_hex = item.get("candidate_unknown_u32_before_name_length_raw_hex")
            if raw_hex is None:
                raise SystemExit(
                    "Survey is missing the new unknown-u32 fields; rerun "
                    "french_forge_resource_prefix_survey.py first."
                )
            value = item["candidate_unknown_u32_before_name_length_le"]
            embedded = item.get("bytes_after_marker_candidate_length_u32_le")
            difference = item.get("unknown_u32_minus_embedded_length")
            rows.append({
                "resource": name,
                "unknown_u32_raw_hex": raw_hex,
                "unknown_u32_le": value,
                "matching_offsets_in_444_byte_forge_header": item.get(
                    "candidate_unknown_u32_exact_matches_in_forge_header_offsets", []
                ),
                "forge_header_exact_match_count": len(item.get(
                    "candidate_unknown_u32_exact_matches_in_forge_header_offsets", []
                )),
                "marker_relative_to_payload": item.get("marker_positions_relative_to_payload_start", [None])[0],
                "candidate_embedded_length_raw_hex": item.get("bytes_after_marker_candidate_length_raw_hex"),
                "candidate_embedded_length_u32_le": embedded,
                "unknown_minus_embedded_length": difference,
            })

    if len(rows) != 3:
        raise SystemExit(f"Expected 3 French resources; found {len(rows)}")
    deltas = [r["unknown_minus_embedded_length"] for r in rows]
    constant_delta = len(set(deltas)) == 1
    result = {
        "status": "FRENCH_PREFIX_UNKNOWN_U32_CORRELATION_COMPLETE",
        "read_only": True,
        "resource_count": len(rows),
        "all_unknown_values_found_in_forge_headers": all(r["forge_header_exact_match_count"] > 0 for r in rows),
        "unknown_minus_embedded_length_values": deltas,
        "constant_delta_across_french_resources": constant_delta,
        "common_delta": deltas[0] if constant_delta else None,
        "resources": rows,
        "interpretation_limits": [
            "Exact byte matches establish correlation only, not semantic meaning.",
            "The four bytes after the marker are treated only as a candidate embedded length.",
            "A candidate embedded length is not proof of complete resource extent.",
            "Only the three French-named resources are included.",
            "No game or Forge data is modified.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", result["status"])
    for r in rows:
        print("\nRESOURCE:", r["resource"])
        print(" unknown u32:", r["unknown_u32_raw_hex"], "=>", r["unknown_u32_le"])
        print(" Forge header exact-match offsets:", r["matching_offsets_in_444_byte_forge_header"])
        print(" marker relative offset:", r["marker_relative_to_payload"])
        print(" candidate embedded length:", r["candidate_embedded_length_raw_hex"],
              "=>", r["candidate_embedded_length_u32_le"])
        print(" unknown - embedded length:", r["unknown_minus_embedded_length"])
    print("\nAll unknown values found in Forge headers:",
          result["all_unknown_values_found_in_forge_headers"])
    print("Unknown-minus-embedded deltas:", deltas)
    print("Constant delta across French resources:", constant_delta)
    print("Common delta:", result["common_delta"])
    print("Report:", OUT)
    print("Read-only correlation complete; field semantics remain unknown.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
