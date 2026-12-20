#!/usr/bin/env python3
"""Locate shared raw-byte runs across French LocalizationPackage prefixes only.

Uses the existing French-only survey report. It reports byte-sequence
coincidences and offsets, without decoding strings or assigning semantics.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "extracted" / "french_forge_resource_prefix_survey.json"
OUT = ROOT / "extracted" / "french_prefix_shared_byte_runs.json"
MIN_RUN = 4


def longest_common_substring(a: bytes, b: bytes) -> tuple[int, int, int]:
    # Returns (length, start_a, start_b); deterministic tie-break: earliest offsets.
    previous = [0] * (len(b) + 1)
    best = (0, 0, 0)
    for i, x in enumerate(a, start=1):
        current = [0] * (len(b) + 1)
        for j, y in enumerate(b, start=1):
            if x == y:
                current[j] = previous[j - 1] + 1
                candidate = (current[j], i - current[j], j - current[j])
                if candidate[0] > best[0] or (
                    candidate[0] == best[0] and candidate[0] > 0
                    and (candidate[1], candidate[2]) < (best[1], best[2])
                ):
                    best = candidate
        previous = current
    return best


def all_offsets(blob: bytes, needle: bytes) -> list[int]:
    out = []
    start = 0
    while True:
        pos = blob.find(needle, start)
        if pos < 0:
            return out
        out.append(pos)
        start = pos + 1


def common_at_same_offsets(items: list[dict]) -> list[dict]:
    max_len = min(len(x["prefix"]) for x in items)
    runs = []
    start = None
    for pos in range(max_len + 1):
        equal = pos < max_len and len({x["prefix"][pos] for x in items}) == 1
        if equal and start is None:
            start = pos
        elif not equal and start is not None:
            length = pos - start
            if length >= MIN_RUN:
                raw = items[0]["prefix"][start:pos]
                runs.append({
                    "offsets": [start, pos],
                    "length": length,
                    "hex": raw.hex(),
                    "resource_offsets": {x["name"]: start for x in items},
                })
            start = None
    return runs


def main() -> int:
    if not SOURCE.is_file():
        raise SystemExit(f"French-only survey report missing: {SOURCE}")
    survey = json.loads(SOURCE.read_text(encoding="utf-8"))
    items = []
    for forge in survey.get("forge_files", []):
        for item in forge.get("resources", []):
            if item.get("status") != "FRENCH_MARKER_FOUND":
                continue
            if not item.get("resource_name", "").startswith("LocalizationPackage_French"):
                continue
            first = bytes.fromhex(item["prefix_0_123_hex"])
            rest = bytes.fromhex(item["prefix_123_to_marker_hex"])
            prefix = first + rest
            if len(prefix) != item["package_prefix_bytes"]:
                raise SystemExit(f"Prefix length mismatch: {item['resource_name']}")
            items.append({"name": item["resource_name"], "prefix": prefix})

    if len(items) < 2:
        raise SystemExit("Insufficient French resources for shared-byte analysis")

    absolute_runs = common_at_same_offsets(items)
    pairwise = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i], items[j]
            length, start_a, start_b = longest_common_substring(a["prefix"], b["prefix"])
            pairwise.append({
                "resource_a": a["name"],
                "resource_b": b["name"],
                "longest_shared_run_bytes": length,
                "offset_a": start_a,
                "offset_b": start_b,
                "hex": a["prefix"][start_a:start_a + length].hex() if length else "",
            })

    # Find the longest contiguous byte sequence present somewhere in every resource.
    shortest = min(items, key=lambda x: len(x["prefix"]))
    common_anywhere = []
    for length in range(len(shortest["prefix"]), MIN_RUN - 1, -1):
        seen = set()
        for start in range(len(shortest["prefix"]) - length + 1):
            seq = shortest["prefix"][start:start + length]
            offsets = [all_offsets(x["prefix"], seq) for x in items]
            if all(offsets):
                common_anywhere.append({
                    "length": length,
                    "hex": seq.hex(),
                    "occurrences": {
                        x["name"]: positions for x, positions in zip(items, offsets)
                    },
                })
        if common_anywhere:
            break

    magic = bytes.fromhex("33aafb5799fa0410")
    class_hash = bytes.fromhex("6f9c3c6e")
    signatures = []
    for item in items:
        signatures.append({
            "resource": item["name"],
            "prefix_bytes": len(item["prefix"]),
            "magic_offsets": all_offsets(item["prefix"], magic),
            "class_hash_offsets": all_offsets(item["prefix"], class_hash),
        })

    result = {
        "status": "FRENCH_PREFIX_SHARED_BYTE_RUNS_COMPLETE",
        "read_only": True,
        "resource_count": len(items),
        "same_absolute_offset_shared_runs_min_4_bytes": absolute_runs,
        "pairwise_longest_shared_contiguous_runs": pairwise,
        "longest_contiguous_sequence_found_in_all_resources": common_anywhere,
        "signature_occurrences": signatures,
        "interpretation_limits": [
            "Only French-named resources from the prior French-only survey are analyzed.",
            "All findings are raw byte coincidences; no field or record semantics are inferred.",
            "A shared sequence may occur at different offsets and may be incidental.",
            "The analysis does not establish complete Forge resource boundaries.",
            "No source files or package bytes are modified.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print("STATUS:", result["status"])
    print("French resources:", len(items))
    print("\nShared runs at identical absolute offsets (minimum 4 bytes):")
    for run in absolute_runs:
        print(" offsets", run["offsets"], "| length", run["length"], "|", run["hex"])
    print("\nPairwise longest shared runs:")
    for pair in pairwise:
        print(pair["resource_a"], "<->", pair["resource_b"],
              "| length", pair["longest_shared_run_bytes"],
              "| offsets", pair["offset_a"], pair["offset_b"],
              "|", pair["hex"])
    print("\nLongest sequence present somewhere in all resources:")
    for run in common_anywhere[:10]:
        print(" length", run["length"], "|", run["hex"],
              "| occurrences", run["occurrences"])
    print("\nSignature offsets:")
    for item in signatures:
        print(item["resource"], "| magic", item["magic_offsets"],
              "| class hash", item["class_hash_offsets"])
    print("\nReport:", OUT)
    return 0


if __name__ == "__main__":
    main()
