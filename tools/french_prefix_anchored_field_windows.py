#!/usr/bin/env python3
"""Extract candidate byte windows around the French resource-name anchors.

French-only, read-only diagnostic. Reports bytes and little-endian candidate
integers without assigning semantics to any field.
"""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "extracted" / "french_forge_resource_prefix_survey.json"
OUT = ROOT / "extracted" / "french_prefix_anchored_field_windows.json"
CLASS_HASH = bytes.fromhex("6f9c3c6e")


def find_all(data: bytes, needle: bytes) -> list[int]:
    result, start = [], 0
    while True:
        pos = data.find(needle, start)
        if pos < 0:
            return result
        result.append(pos)
        start = pos + 1


def u32le(data: bytes) -> int | None:
    return int.from_bytes(data, "little") if len(data) == 4 else None


def main() -> int:
    if not SOURCE.is_file():
        raise SystemExit(f"Missing survey: {SOURCE}")
    survey = json.loads(SOURCE.read_text(encoding="utf-8"))
    results = []

    for forge in survey.get("forge_files", []):
        for item in forge.get("resources", []):
            name = item.get("resource_name", "")
            if item.get("status") != "FRENCH_MARKER_FOUND" or not name.startswith("LocalizationPackage_French"):
                continue
            prefix = bytes.fromhex(item["prefix_0_123_hex"]) + bytes.fromhex(item["prefix_123_to_marker_hex"])
            name_bytes = name.encode("ascii")
            name_positions = find_all(prefix, name_bytes)
            hash_positions = find_all(prefix, CLASS_HASH)
            if len(name_positions) != 1 or len(hash_positions) < 2:
                raise SystemExit(f"Unexpected anchors for {name}: names={name_positions}, hashes={hash_positions}")
            ns = name_positions[0]
            ne = ns + len(name_bytes)
            before_hash = ns - 12
            after_hash = ne + 6
            if before_hash < 0 or prefix[before_hash:before_hash+4] != CLASS_HASH:
                raise SystemExit(f"Pre-name class hash anchor mismatch: {name}")
            if prefix[after_hash:after_hash+4] != CLASS_HASH:
                raise SystemExit(f"Post-name class hash anchor mismatch: {name}")

            pre_window = prefix[ns-12:ns]
            post_name_gap = prefix[ne:ne+6]
            post_hash_tail = prefix[after_hash+4:min(len(prefix), after_hash+20)]
            pre_hash_context = prefix[max(0, ns-24):ns-12]
            after_name_6 = prefix[ne:ne+6]
            candidate_4byte_values = []
            for start in range(0, len(pre_hash_context)-3, 4):
                chunk = pre_hash_context[start:start+4]
                candidate_4byte_values.append({
                    "relative_offset": start,
                    "hex": chunk.hex(),
                    "u32_le": u32le(chunk),
                })

            prefix_resource_id_raw = post_name_gap[2:6]
            prefix_resource_id_le = u32le(prefix_resource_id_raw)
            header_id_raw_hex = item.get("resource_header_candidate_id_raw_hex")
            header_id_le = item.get("resource_header_candidate_id_u32_le")
            results.append({
                "resource": name,
                "prefix_resource_id_candidate": {
                    "raw_hex": prefix_resource_id_raw.hex(),
                    "u32_le": prefix_resource_id_le,
                    "matches_forge_header_candidate": (header_id_raw_hex is not None and prefix_resource_id_raw.hex() == header_id_raw_hex),
                    "forge_header_raw_hex": header_id_raw_hex,
                    "forge_header_u32_le": header_id_le,
                },
                "prefix_bytes": len(prefix),
                "name_start": ns,
                "name_length": len(name_bytes),
                "name_end": ne,
                "pre_name_anchor": {
                    "relative_to_name": -12,
                    "absolute_offset": before_hash,
                    "hex": pre_window.hex(),
                    "class_hash": pre_window[:4] == CLASS_HASH,
                },
                "post_name_six_bytes": {
                    "absolute_offset": ne,
                    "hex": post_name_gap.hex(),
                    "bytes": list(post_name_gap),
                    "first_u16_le": int.from_bytes(post_name_gap[:2], "little"),
                    "last_u32_le": u32le(post_name_gap[2:6]),
                },
                "post_name_anchor": {
                    "relative_to_name_end": 6,
                    "absolute_offset": after_hash,
                    "hex": prefix[after_hash:after_hash+4].hex(),
                    "class_hash": True,
                },
                "post_hash_following_bytes": {
                    "absolute_offset": after_hash+4,
                    "hex": post_hash_tail.hex(),
                    "bytes": list(post_hash_tail),
                },
                "pre_hash_context_12_bytes": {
                    "absolute_offset": ns-24,
                    "hex": pre_hash_context.hex(),
                    "four_byte_chunks": candidate_4byte_values,
                },
                "other_class_hash_offsets": hash_positions,
            })

    if len(results) != 3:
        raise SystemExit(f"Expected 3 French resources; found {len(results)}")

    checks = {
        "all_pre_name_hash_at_minus_12": all(r["pre_name_anchor"]["class_hash"] for r in results),
        "all_post_name_hash_at_plus_6": all(r["post_name_anchor"]["class_hash"] for r in results),
        "same_six_bytes_immediately_after_name": len({r["post_name_six_bytes"]["hex"] for r in results}) == 1,
        "same_bytes_after_second_hash": len({r["post_hash_following_bytes"]["hex"] for r in results}) == 1,
        "all_pre_name_hash_at_minus_12": all(r["pre_name_anchor"]["class_hash"] for r in results),
        "all_prefix_resource_ids_match_forge_header_candidate": all(r["prefix_resource_id_candidate"]["matches_forge_header_candidate"] for r in results),
    }
    report = {
        "status": "FRENCH_PREFIX_ANCHORED_FIELD_WINDOWS_COMPLETE",
        "read_only": True,
        "resource_count": len(results),
        "cross_resource_checks": checks,
        "resources": results,
        "limits": [
            "Only French-named resource prefixes from the existing French-only survey are used.",
            "The four-byte value after the 00 01 prefix is compared with bytes 391..394 of the corresponding 444-byte Forge resource header.",
            "A matching value supports Resource ID correspondence but does not identify neighboring field meanings.",
            "All other candidate integers are raw little-endian interpretations, not semantic field identifications.",
            "Repeated anchor positions do not prove a formal record layout.",
            "No resource or game file is modified.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("STATUS:", report["status"])
    for r in results:
        print("\nRESOURCE:", r["resource"])
        print(" name start/length/end:", r["name_start"], r["name_length"], r["name_end"])
        print(" pre-name hash [-12]:", r["pre_name_anchor"]["absolute_offset"], r["pre_name_anchor"]["hex"])
        print(" six bytes after name:", r["post_name_six_bytes"]["hex"], "bytes=", r["post_name_six_bytes"]["bytes"])
        print("   first u16 LE:", r["post_name_six_bytes"]["first_u16_le"])
        print("   last u32 LE:", r["post_name_six_bytes"]["last_u32_le"])
        print("   prefix Resource ID candidate:", r["prefix_resource_id_candidate"]["raw_hex"], "=>", hex(r["prefix_resource_id_candidate"]["u32_le"] or 0))
        print("   Forge header candidate:", r["prefix_resource_id_candidate"]["forge_header_raw_hex"], "| match:", r["prefix_resource_id_candidate"]["matches_forge_header_candidate"])
        print(" post-name hash [+6]:", r["post_name_anchor"]["absolute_offset"], r["post_name_anchor"]["hex"])
        print(" bytes after second hash:", r["post_hash_following_bytes"]["hex"])
        print(" pre-hash context:", r["pre_hash_context_12_bytes"]["hex"])
    print("\nCROSS-RESOURCE CHECKS:")
    for key, value in checks.items():
        print(" ", key, "=", value)
    print("\nReport:", OUT)
    print("Read-only anchored-window analysis complete; semantics remain unassigned.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
