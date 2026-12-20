#!/usr/bin/env python3
"""Read-only survey of French-named LocalizationPackage resources in known Forge files.

The scan is deliberately restricted to the literal French resource-name prefix.
It does not inspect or decode resources for other languages, and it does not
assign semantics to undocumented Forge header or package-prefix fields.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
GAME = Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" / "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood"
FORGE_FILES = (GAME / "DataPC.forge", GAME / "DataPC_extra.forge")
OUT = ROOT / "extracted" / "french_forge_resource_prefix_survey.json"

FRENCH_NAME_PREFIX = b"LocalizationPackage_French"
FILEDATA = b"FILEDATA"
MARKER = bytes.fromhex("b58983d2")
MAGIC = bytes.fromhex("33aafb5799fa0410")
CLASS_HASH_LE = bytes.fromhex("6f9c3c6e")
RESOURCE_HEADER_BYTES = 444
MARKER_SEARCH_BYTES = 4096
KNOWN_SUBTITLE_RESOURCE_OFFSET = 43381208
KNOWN_SUBTITLE_PREFIX_SHA256 = "f2d9b951acd8327d194c82838d97e80968aae5d7b5c11dd829bccb788b17b2f6"


class SurveyError(Exception):
    pass


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def find_all(blob: bytes, needle: bytes) -> list[int]:
    found = []
    pos = 0
    while True:
        pos = blob.find(needle, pos)
        if pos < 0:
            return found
        found.append(pos)
        pos += 1


def scan_file(path: Path) -> dict:
    if not path.is_file():
        return {"file": path.name, "status": "MISSING"}
    blob = path.read_bytes()
    name_positions = find_all(blob, FRENCH_NAME_PREFIX)
    candidates = []
    rejected = []
    for name_pos in name_positions:
        resource_start = name_pos - len(FILEDATA)
        if resource_start < 0 or blob[resource_start:name_pos] != FILEDATA:
            rejected.append({"name_offset": name_pos, "reason": "not immediately preceded by FILEDATA"})
            continue
        header_end = resource_start + RESOURCE_HEADER_BYTES
        if header_end > len(blob):
            candidates.append({"resource_offset": resource_start, "status": "TRUNCATED_RESOURCE_HEADER"})
            continue
        header = blob[resource_start:header_end]
        name_end = header.find(b"\x00", len(FILEDATA))
        if name_end < 0:
            name_end = min(len(header), len(FILEDATA) + 128)
        resource_name = header[len(FILEDATA):name_end].decode("ascii", "replace")
        payload_start = header_end
        search_end = min(len(blob), payload_start + MARKER_SEARCH_BYTES)
        marker_positions = find_all(blob[payload_start:search_end], MARKER)
        item = {
            "resource_offset": resource_start,
            "name_offset": name_pos,
            "resource_name": resource_name,
            "resource_header_sha256": sha(header),
            "resource_header_candidate_id_offset": 391,
            "resource_header_candidate_id_raw_hex": header[391:395].hex() if len(header) >= 395 else None,
            "resource_header_candidate_id_u32_le": int.from_bytes(header[391:395], "little") if len(header) >= 395 else None,
            "payload_start_offset": payload_start,
            "marker_positions_relative_to_payload_start": marker_positions,
            "marker_search_window_bytes": search_end - payload_start,
            "header_name_matches_french_prefix": resource_name.startswith("LocalizationPackage_French"),
        }
        if len(marker_positions) == 1:
            marker_rel = marker_positions[0]
            prefix = blob[payload_start:payload_start + marker_rel]
            exact_name = resource_name.encode("ascii")
            exact_name_positions = find_all(prefix, exact_name)
            unknown_u32_raw = None
            unknown_u32_value = None
            unknown_u32_header_offsets = []
            if len(exact_name_positions) == 1:
                name_start = exact_name_positions[0]
                if name_start >= 8:
                    unknown_u32_raw = prefix[name_start - 8:name_start - 4]
                    unknown_u32_value = int.from_bytes(unknown_u32_raw, "little")
                    unknown_u32_header_offsets = find_all(header, unknown_u32_raw)
            marker_absolute = payload_start + marker_rel
            embedded_length_raw = blob[marker_absolute + 4:marker_absolute + 8]
            embedded_length_le = int.from_bytes(embedded_length_raw, "little") if len(embedded_length_raw) == 4 else None
            item.update({
                "candidate_unknown_u32_before_name_length_raw_hex": unknown_u32_raw.hex() if unknown_u32_raw else None,
                "candidate_unknown_u32_before_name_length_le": unknown_u32_value,
                "candidate_unknown_u32_exact_matches_in_forge_header_offsets": unknown_u32_header_offsets,
                "marker_absolute_offset": marker_absolute,
                "bytes_after_marker_candidate_length_raw_hex": embedded_length_raw.hex(),
                "bytes_after_marker_candidate_length_u32_le": embedded_length_le,
                "unknown_u32_minus_embedded_length": (
                    unknown_u32_value - embedded_length_le
                    if unknown_u32_value is not None and embedded_length_le is not None else None
                ),

                "status": "FRENCH_MARKER_FOUND",
                "package_prefix_bytes": len(prefix),
                "package_prefix_sha256": sha(prefix),
                "prefix_first_123_sha256": sha(prefix[:123]) if len(prefix) >= 123 else None,
                "prefix_first_123_matches_known_subtitle": (
                    len(prefix) >= 123 and sha(prefix[:123]) == KNOWN_SUBTITLE_PREFIX_SHA256
                ),
                "magic_at_prefix_0": prefix[:8] == MAGIC,
                "magic_at_prefix_41": len(prefix) >= 49 and prefix[41:49] == MAGIC,
                "class_hash_at_prefix_82": len(prefix) >= 86 and prefix[82:86] == CLASS_HASH_LE,
                "first_15_bytes_blocks_0_41_equal": (
                    len(prefix) >= 56 and prefix[:15] == prefix[41:56]
                ),
                "prefix_0_123_hex": prefix[:123].hex() if len(prefix) >= 123 else prefix.hex(),
                "prefix_123_to_marker_hex": prefix[123:].hex() if len(prefix) >= 123 else None,
            })
        else:
            item.update({
                "status": "MARKER_MISSING_OR_AMBIGUOUS_IN_SEARCH_WINDOW",
                "prefix_structure_checks": None,
            })
        candidates.append(item)

    return {
        "file": path.name,
        "file_bytes": len(blob),
        "file_sha256": sha(blob),
        "french_name_occurrences": len(name_positions),
        "valid_filedata_candidates": len(candidates),
        "rejected_name_occurrences": rejected,
        "resources": candidates,
    }


def main() -> int:
    reports = [scan_file(path) for path in FORGE_FILES]
    found = [
        resource
        for report in reports
        for resource in report.get("resources", [])
        if resource.get("status") == "FRENCH_MARKER_FOUND"
    ]
    result = {
        "status": "FRENCH_FORGE_RESOURCE_PREFIX_SURVEY_COMPLETE",
        "read_only": True,
        "scope": "Only resource names containing the literal LocalizationPackage_French prefix are considered.",
        "forge_files": reports,
        "french_resources_with_marker": len(found),
        "interpretation_limits": [
            "A name occurrence is treated as a resource candidate only when immediately preceded by FILEDATA.",
            "Only the first 4096 payload bytes after the known 444-byte resource header are searched for the indexed marker.",
            "A marker found in that window is a candidate package boundary, not proof of the full resource length.",
            "The 41-byte repetition checks test recurrence only; they do not assign semantics to the blocks.",
            "No resources for other languages are opened, decoded, or compared.",
            "No Forge or extracted package bytes are modified.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print("STATUS:", result["status"])
    for report in reports:
        print("\nFORGE:", report["file"], "| bytes:", report.get("file_bytes", "n/a"))
        print("French-name occurrences:", report.get("french_name_occurrences", 0),
              "| FILEDATA candidates:", report.get("valid_filedata_candidates", 0))
        for item in report.get("resources", []):
            print(" Resource:", item.get("resource_name", "unknown"),
                  "| offset:", item["resource_offset"], "| status:", item["status"])
            if item.get("status") == "FRENCH_MARKER_FOUND":
                print("  prefix bytes:", item["package_prefix_bytes"],
                      "| magic@0:", item["magic_at_prefix_0"],
                      "| magic@41:", item["magic_at_prefix_41"],
                      "| classhash@82:", item["class_hash_at_prefix_82"],
                      "| first15 repeat:", item["first_15_bytes_blocks_0_41_equal"])
    print("\nFrench resources with marker:", len(found))
    print("Report:", OUT)
    print("Read-only French-only Forge resource survey complete.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (SurveyError, OSError) as exc:
        raise SystemExit(f"FRENCH FORGE RESOURCE SURVEY FAILED: {exc}")
