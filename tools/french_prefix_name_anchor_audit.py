#!/usr/bin/env python3
"""Audit French resource-name anchors and nearby class-hash positions.

Consumes only the existing French-only prefix survey. This is a read-only
byte-layout diagnostic: it does not decode game text or assign field meanings.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "extracted" / "french_forge_resource_prefix_survey.json"
OUT = ROOT / "extracted" / "french_prefix_name_anchor_audit.json"
CLASS_HASH = bytes.fromhex("6f9c3c6e")
MAGIC = bytes.fromhex("33aafb5799fa0410")


def offsets(data: bytes, needle: bytes) -> list[int]:
    result = []
    start = 0
    while True:
        pos = data.find(needle, start)
        if pos < 0:
            return result
        result.append(pos)
        start = pos + 1


def main() -> int:
    if not SOURCE.is_file():
        raise SystemExit(f"Missing French-only survey: {SOURCE}")
    survey = json.loads(SOURCE.read_text(encoding="utf-8"))
    rows = []

    for forge in survey.get("forge_files", []):
        for item in forge.get("resources", []):
            name = item.get("resource_name", "")
            if item.get("status") != "FRENCH_MARKER_FOUND":
                continue
            if not name.startswith("LocalizationPackage_French"):
                continue

            prefix = bytes.fromhex(item["prefix_0_123_hex"]) + bytes.fromhex(
                item["prefix_123_to_marker_hex"]
            )
            needle = name.encode("ascii")
            name_positions = offsets(prefix, needle)
            if len(name_positions) != 1:
                raise SystemExit(
                    f"Expected one exact resource-name occurrence for {name}; "
                    f"found {name_positions}"
                )
            name_start = name_positions[0]
            name_end = name_start + len(needle)
            hashes = offsets(prefix, CLASS_HASH)
            magic = offsets(prefix, MAGIC)

            before_start = max(0, name_start - 24)
            after_end = min(len(prefix), name_end + 24)
            rows.append({
                "resource": name,
                "prefix_bytes": len(prefix),
                "name_start": name_start,
                "name_length": len(needle),
                "name_end_exclusive": name_end,
                "class_hash_offsets": hashes,
                "class_hash_relative_to_name_start": [p - name_start for p in hashes],
                "class_hash_relative_to_name_end": [p - name_end for p in hashes],
                "class_hash_at_name_minus_12": (name_start >= 12 and prefix[name_start - 12:name_start - 8] == CLASS_HASH),
                "magic_offsets": magic,
                "bytes_before_name_24": prefix[before_start:name_start].hex(),
                "bytes_after_name_24": prefix[name_end:after_end].hex(),
                "name_and_following_32": prefix[name_start:min(len(prefix), name_end + 32)].hex(),
                "prefix_tail_after_name_hex": prefix[name_end:].hex(),
            })

    if len(rows) != 3:
        raise SystemExit(f"Expected exactly 3 French resources, found {len(rows)}")

    before_values = {r["bytes_before_name_24"] for r in rows}
    after_values = {r["bytes_after_name_24"] for r in rows}
    relative_hash_values = {tuple(r["class_hash_relative_to_name_start"]) for r in rows}

    result = {
        "status": "FRENCH_PREFIX_NAME_ANCHOR_AUDIT_COMPLETE",
        "read_only": True,
        "resource_count": len(rows),
        "resources": rows,
        "cross_resource_checks": {
            "all_class_hash_at_name_minus_12": all(r["class_hash_at_name_minus_12"] for r in rows),
            "same_24_bytes_immediately_before_name": len(before_values) == 1,
            "same_24_bytes_immediately_after_name": len(after_values) == 1,
            "same_class_hash_relative_offsets": len(relative_hash_values) == 1,
        },
        "interpretation_limits": [
            "Resource names are matched as exact ASCII byte sequences in French resource prefixes.",
            "Offsets describe byte positions only; no field semantics are assigned.",
            "The class-hash coincidence at name_start minus 12 is not proof of a complete record structure.",
            "The prefix scan boundary comes from the existing French-only survey and is not a full resource-boundary proof.",
            "No game files or source resources are modified.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print("STATUS:", result["status"])
    print("French resources:", len(rows))
    for row in rows:
        print("\nRESOURCE:", row["resource"])
        print(" prefix bytes:", row["prefix_bytes"])
        print(" name start/length/end:", row["name_start"], row["name_length"], row["name_end_exclusive"])
        print(" class hash offsets:", row["class_hash_offsets"])
        print(" class hash relative to name start:", row["class_hash_relative_to_name_start"])
        print(" class hash at name - 12:", row["class_hash_at_name_minus_12"])
        print(" bytes before name (up to 24):", row["bytes_before_name_24"])
        print(" bytes after name (up to 24):", row["bytes_after_name_24"])
        print(" name + following 32 bytes:", row["name_and_following_32"])
    print("\nCROSS-RESOURCE CHECKS:")
    for key, value in result["cross_resource_checks"].items():
        print(" ", key, "=", value)
    print("\nReport:", OUT)
    print("Read-only byte-anchor audit complete; field semantics remain unknown.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
