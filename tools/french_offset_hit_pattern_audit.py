#!/usr/bin/env python3
"""Read-only statistical triage of repeated Forge offset hits."""
from pathlib import Path
import json, hashlib, collections

ROOT = Path.home() / "ACB_AR_WORK"
SRC = ROOT / "extracted" / "french_offset_hit_context_audit.json"
OUT = ROOT / "extracted" / "french_offset_hit_pattern_audit.json"

def main():
    if not SRC.is_file():
        raise SystemExit("ERROR: missing " + str(SRC))
    src = json.loads(SRC.read_text(encoding="utf-8"))
    rows = []
    for item in src.get("values", []):
        for h in item.get("occurrences", []):
            pos = h["file_offset"]
            before = h.get("context_hex_before_12", "")
            after = h.get("context_hex_after_12", "")
            sig = before + "|" + after
            rows.append({
                "value": item["value_u32"], "pos": pos,
                "signature": sig, "alignment4": pos % 4,
                "alignment8": pos % 8, "alignment16": pos % 16,
                "inside": h.get("inside_known_resource", False),
                "owners": h.get("containing_resources", [])
            })
    by_sig = collections.defaultdict(list)
    by_value = collections.defaultdict(list)
    for r in rows:
        by_sig[r["signature"]].append(r)
        by_value[r["value"]].append(r)
    repeated = []
    for sig, group in by_sig.items():
        if len(group) > 1:
            repeated.append({
                "count": len(group), "positions": sorted(x["pos"] for x in group),
                "values": sorted(set(x["value"] for x in group)),
                "context_signature": sig
            })
    repeated.sort(key=lambda x: (-x["count"], x["positions"][0]))
    value_stats = []
    for value, group in sorted(by_value.items()):
        positions = sorted(x["pos"] for x in group)
        gaps = [b-a for a,b in zip(positions, positions[1:])]
        value_stats.append({
            "value": value, "hits": len(group),
            "alignment4_counts": dict(collections.Counter(str(x["alignment4"]) for x in group)),
            "alignment16_counts": dict(collections.Counter(str(x["alignment16"]) for x in group)),
            "minimum_gap": min(gaps) if gaps else None,
            "maximum_gap": max(gaps) if gaps else None,
            "hits_inside_known_resources": sum(x["inside"] for x in group)
        })
    result = {
        "status": "FRENCH_OFFSET_HIT_PATTERN_AUDIT_COMPLETE",
        "read_only": True,
        "forge_sha256": src.get("forge_sha256"),
        "total_occurrences": len(rows),
        "distinct_context_signatures": len(by_sig),
        "repeated_context_signatures": len(repeated),
        "values": value_stats,
        "most_repeated_contexts": repeated[:30],
        "interpretation_limits": [
            "Context similarity and byte alignment are statistical clues only.",
            "Repeated context does not prove a pointer, index, or relocation record.",
            "No Forge bytes are modified."
        ]
    }
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", result["status"])
    print("Occurrences:", len(rows))
    print("Distinct context signatures:", len(by_sig))
    print("Repeated context signatures:", len(repeated))
    print("VALUE ALIGNMENT/GAPS:")
    for x in value_stats:
        print("VALUE", x["value"], "| hits:", x["hits"],
              "| mod4:", x["alignment4_counts"],
              "| mod16:", x["alignment16_counts"],
              "| gap:", x["minimum_gap"], "-", x["maximum_gap"])
    print("TOP REPEATED CONTEXTS:")
    for x in repeated[:15]:
        print("COUNT", x["count"], "| values:", x["values"],
              "| positions:", x["positions"][:12],
              "| context:", x["context_signature"])
    print("Report:", OUT)
    print("Read-only; no Forge changes.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
