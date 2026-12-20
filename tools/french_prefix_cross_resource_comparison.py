#!/usr/bin/env python3
"""Compare raw prefix blocks across French LocalizationPackage resources only.

Consumes the JSON produced by french_forge_resource_prefix_survey.py. It
compares bytes without decoding game text or assigning meanings to fields.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "extracted" / "french_forge_resource_prefix_survey.json"
OUT = ROOT / "extracted" / "french_prefix_cross_resource_comparison.json"
BLOCK = 41
CLASS_HASH = bytes.fromhex("6f9c3c6e")
MAGIC = bytes.fromhex("33aafb5799fa0410")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def common_prefix(a: bytes, b: bytes) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def common_suffix(a: bytes, b: bytes) -> int:
    n = 0
    for x, y in zip(reversed(a), reversed(b)):
        if x != y:
            break
        n += 1
    return n


def compare(a: bytes, b: bytes) -> dict:
    n = min(len(a), len(b))
    return {
        "length_a": len(a),
        "length_b": len(b),
        "exact_equal": a == b,
        "common_prefix_bytes": common_prefix(a, b),
        "common_suffix_bytes": common_suffix(a, b),
        "equal_positions_in_shared_length": sum(x == y for x, y in zip(a[:n], b[:n])),
        "different_positions_in_shared_length": sum(x != y for x, y in zip(a[:n], b[:n])),
        "sha256_a": sha(a),
        "sha256_b": sha(b),
    }


def main() -> int:
    if not SOURCE.is_file():
        raise SystemExit(f"Survey report missing: {SOURCE}")
    survey = json.loads(SOURCE.read_text(encoding="utf-8"))
    resources = []
    for forge in survey.get("forge_files", []):
        for item in forge.get("resources", []):
            if item.get("status") != "FRENCH_MARKER_FOUND":
                continue
            raw_hex = item.get("prefix_0_123_hex")
            tail_hex = item.get("prefix_123_to_marker_hex")
            if raw_hex is None or tail_hex is None:
                raise SystemExit(f"Incomplete prefix evidence for {item.get('resource_name')}")
            prefix = bytes.fromhex(raw_hex) + bytes.fromhex(tail_hex)
            if len(prefix) != item.get("package_prefix_bytes"):
                raise SystemExit(f"Prefix length mismatch for {item.get('resource_name')}")
            resources.append({
                "name": item["resource_name"],
                "forge_file": next((x["file"] for x in survey["forge_files"] if item in x.get("resources", [])), "unknown"),
                "resource_offset": item["resource_offset"],
                "prefix": prefix,
            })

    if len(resources) < 2:
        raise SystemExit("Need at least two French resources with marker for cross-resource comparison")

    reports = []
    for resource in resources:
        prefix = resource["prefix"]
        blocks = []
        for index, start in enumerate(range(0, min(len(prefix), BLOCK * 3), BLOCK)):
            chunk = prefix[start:start + BLOCK]
            blocks.append({
                "block_index": index,
                "prefix_range": [start, start + len(chunk)],
                "bytes": len(chunk),
                "sha256": sha(chunk),
                "magic_at_block_start": chunk.startswith(MAGIC),
                "class_hash_offsets_within_block": [
                    pos for pos in range(max(0, len(chunk) - len(CLASS_HASH) + 1))
                    if chunk[pos:pos + len(CLASS_HASH)] == CLASS_HASH
                ],
                "hex": chunk.hex(),
            })
        remainder = prefix[BLOCK * 3:]
        class_offsets = [
            pos for pos in range(max(0, len(prefix) - len(CLASS_HASH) + 1))
            if prefix[pos:pos + len(CLASS_HASH)] == CLASS_HASH
        ]
        reports.append({
            "name": resource["name"],
            "forge_file": resource["forge_file"],
            "resource_offset": resource["resource_offset"],
            "prefix_bytes": len(prefix),
            "prefix_sha256": sha(prefix),
            "blocks_41_bytes": blocks,
            "remainder_after_123_bytes": {
                "offset": BLOCK * 3,
                "bytes": len(remainder),
                "hex": remainder.hex(),
                "sha256": sha(remainder),
            },
            "class_hash_offsets_in_full_prefix": class_offsets,
        })

    pairwise = []
    for i in range(len(resources)):
        for j in range(i + 1, len(resources)):
            a, b = resources[i], resources[j]
            pairwise.append({
                "resource_a": a["name"],
                "resource_b": b["name"],
                "full_prefix": compare(a["prefix"], b["prefix"]),
                "block_comparisons": [
                    {
                        "block_index": k,
                        "comparison": compare(
                            a["prefix"][k * BLOCK:(k + 1) * BLOCK],
                            b["prefix"][k * BLOCK:(k + 1) * BLOCK],
                        ),
                    }
                    for k in range(3)
                ],
            })

    result = {
        "status": "FRENCH_PREFIX_CROSS_RESOURCE_COMPARISON_COMPLETE",
        "read_only": True,
        "resource_count": len(resources),
        "resources": reports,
        "pairwise_comparisons": pairwise,
        "interpretation_limits": [
            "Only French-named LocalizationPackage resources from the prior survey are compared.",
            "Comparisons are byte-level only; no game text is decoded.",
            "Equal byte patterns do not establish field meanings or record boundaries.",
            "The survey's bounded marker search does not establish complete resource lengths.",
            "No Forge or package bytes are modified.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print("STATUS:", result["status"])
    print("French resources compared:", len(resources))
    for item in reports:
        print("\nRESOURCE:", item["name"], "| prefix bytes:", item["prefix_bytes"])
        for block in item["blocks_41_bytes"]:
            print(" Block", block["block_index"], "| bytes:", block["bytes"],
                  "| magic:", block["magic_at_block_start"],
                  "| class hash offsets:", block["class_hash_offsets_within_block"],
                  "| sha256:", block["sha256"])
        print(" Remainder after byte 123:", item["remainder_after_123_bytes"]["bytes"], "bytes")
        print(" Class hash offsets in prefix:", item["class_hash_offsets_in_full_prefix"])
    print("\nPAIRWISE:")
    for item in pairwise:
        full = item["full_prefix"]
        print(item["resource_a"], "<->", item["resource_b"],
              "| exact:", full["exact_equal"],
              "| common prefix:", full["common_prefix_bytes"],
              "| shared-length differences:", full["different_positions_in_shared_length"])
        for block in item["block_comparisons"]:
            c = block["comparison"]
            print(" Block", block["block_index"], "| equal:", c["exact_equal"],
                  "| common prefix:", c["common_prefix_bytes"],
                  "| differences:", c["different_positions_in_shared_length"])
    print("\nReport:", OUT)
    print("Read-only byte comparison complete; field semantics remain unknown.")
    return 0


if __name__ == "__main__":
    main()
