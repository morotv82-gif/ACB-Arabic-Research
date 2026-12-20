#!/usr/bin/env python3
"""Audit the observed +33 length relation against candidate byte ranges.

Uses only the French-only resource-prefix survey JSON. The report lays out
candidate offsets and arithmetic components; it deliberately does not assign
a semantic name to the unknown u32.
"""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "extracted" / "french_forge_resource_prefix_survey.json"
OUT = ROOT / "extracted" / "french_prefix_length_scope_audit.json"
PRE_MARKER_CANDIDATE_BYTES = 33
MARKER_AND_LENGTH_BYTES = 8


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
            marker = item.get("marker_positions_relative_to_payload_start", [None])[0]
            if marker is None or marker < PRE_MARKER_CANDIDATE_BYTES:
                raise SystemExit(f"Invalid marker position for {name}")
            name_bytes = name.encode("ascii")
            positions = []
            start = 0
            while True:
                pos = prefix.find(name_bytes, start)
                if pos < 0:
                    break
                positions.append(pos)
                start = pos + 1
            if len(positions) != 1:
                raise SystemExit(f"Expected one resource-name anchor for {name}; got {positions}")
            name_start = positions[0]
            unknown_raw = prefix[name_start - 8:name_start - 4]
            unknown = int.from_bytes(unknown_raw, "little")
            length_raw = item.get("bytes_after_marker_candidate_length_raw_hex")
            if not length_raw:
                raise SystemExit(f"Missing marker length bytes for {name}")
            indexed_length = int.from_bytes(bytes.fromhex(length_raw), "little")
            indexed_start = marker + MARKER_AND_LENGTH_BYTES
            declared_index_end = indexed_start + indexed_length
            candidate_inner_header_start = marker - PRE_MARKER_CANDIDATE_BYTES
            candidate_inner_header_plus_index = PRE_MARKER_CANDIDATE_BYTES + indexed_length
            physical_candidate_span = declared_index_end - candidate_inner_header_start
            rows.append({
                "resource": name,
                "marker_offset_in_payload": marker,
                "candidate_pre_marker_header_start": candidate_inner_header_start,
                "candidate_pre_marker_header_bytes": PRE_MARKER_CANDIDATE_BYTES,
                "marker_and_length_field_bytes": MARKER_AND_LENGTH_BYTES,
                "indexed_data_start_in_payload": indexed_start,
                "embedded_indexed_length_u32_le": indexed_length,
                "declared_indexed_end_offset": declared_index_end,
                "unknown_u32_field_offset_in_prefix": name_start - 8,
                "unknown_u32_raw_hex": unknown_raw.hex(),
                "unknown_u32_value": unknown,
                "candidate_header_plus_indexed_data_sum": candidate_inner_header_plus_index,
                "unknown_equals_header_plus_indexed_data_sum": unknown == candidate_inner_header_plus_index,
                "physical_span_from_candidate_header_to_declared_index_end": physical_candidate_span,
                "physical_span_minus_unknown": physical_candidate_span - unknown,
                "unknown_excludes_marker_and_length_byte_count": physical_candidate_span - unknown == MARKER_AND_LENGTH_BYTES,
            })

    if len(rows) != 3:
        raise SystemExit(f"Expected exactly 3 French resources; found {len(rows)}")
    result = {
        "status": "FRENCH_PREFIX_LENGTH_SCOPE_AUDIT_COMPLETE",
        "read_only": True,
        "resource_count": len(rows),
        "all_unknown_values_equal_33_plus_embedded_index_length": all(
            r["unknown_equals_header_plus_indexed_data_sum"] for r in rows
        ),
        "all_physical_spans_exceed_unknown_by_8": all(
            r["unknown_excludes_marker_and_length_byte_count"] for r in rows
        ),
        "candidate_header_bytes": PRE_MARKER_CANDIDATE_BYTES,
        "marker_and_length_bytes": MARKER_AND_LENGTH_BYTES,
        "resources": rows,
        "interpretation_limits": [
            "The 33-byte pre-marker region is a candidate header inferred from the marker and related format evidence, not an independently proven object boundary.",
            "The arithmetic shows a consistent component sum; it does not prove the unknown u32 is a length field or define its formal scope.",
            "The eight marker/length bytes lie inside the physical span but are not included in the observed unknown-u32 value.",
            "Only the three French-named resources are examined.",
            "No game, Forge, extracted package, or CSV files are modified.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", result["status"])
    for row in rows:
        print("\\nRESOURCE:", row["resource"])
        print(" candidate pre-marker header:", row["candidate_pre_marker_header_start"],
              "..", row["marker_offset_in_payload"] - 1,
              "(", row["candidate_pre_marker_header_bytes"], "bytes )")
        print(" marker/length:", row["marker_offset_in_payload"], "..",
              row["indexed_data_start_in_payload"] - 1,
              "(", row["marker_and_length_field_bytes"], "bytes )")
        print(" indexed data:", row["indexed_data_start_in_payload"], "..",
              row["declared_indexed_end_offset"] - 1,
              "(", row["embedded_indexed_length_u32_le"], "bytes )")
        print(" unknown u32:", row["unknown_u32_raw_hex"], "=>", row["unknown_u32_value"])
        print(" 33 + indexed length:", row["candidate_header_plus_indexed_data_sum"],
              "| exact match:", row["unknown_equals_header_plus_indexed_data_sum"])
        print(" physical span - unknown:", row["physical_span_minus_unknown"],
              "| equals marker/length bytes:", row["unknown_excludes_marker_and_length_byte_count"])
    print("\\nAll unknown values equal 33 + embedded indexed length:",
          result["all_unknown_values_equal_33_plus_embedded_index_length"])
    print("All physical spans exceed unknown by 8:",
          result["all_physical_spans_exceed_unknown_by_8"])
    print("Report:", OUT)
    print("Read-only length-scope audit complete; field semantics remain unassigned.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
