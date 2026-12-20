#!/usr/bin/env python3
"""Build a read-only, complete byte-ownership map for the French payload.

Known structures are assigned their inventory region names. Every byte outside
those structures is explicitly marked opaque/unknown and preserved. Decoder
read extents are diagnostic aliases only; they do not claim byte ownership.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
INVENTORY = ROOT / "extracted" / "french_package_layout_inventory.json"
OUTPUT = ROOT / "extracted" / "french_byte_ownership_map.json"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    for path in (SOURCE, INVENTORY):
        if not path.is_file():
            raise SystemExit(f"Required French-only input missing: {path}")

    package = SOURCE.read_bytes()
    inv = json.loads(INVENTORY.read_text(encoding="utf-8"))

    actual_hash = sha256_bytes(package)
    if actual_hash != inv.get("source_package_sha256"):
        raise SystemExit("Inventory/source SHA-256 mismatch; rerun French layout inventory")
    if inv.get("status") != "LAYOUT_INVENTORIED":
        raise SystemExit("Inventory status is not LAYOUT_INVENTORIED")
    if not inv.get("all_decoded_text_matches_french_csv"):
        raise SystemExit("French text verification is not complete")

    package_size = len(package)
    indexed_start = int(inv["indexed_data_offset_in_package"])
    indexed_size = int(inv["indexed_data_bytes"])
    indexed_end = indexed_start + indexed_size
    if indexed_start < 0 or indexed_end != package_size:
        raise SystemExit(
            f"Unexpected package/indexed bounds: prefix={indexed_start}, "
            f"indexed_end={indexed_end}, package={package_size}"
        )

    # Prefix bytes are retained as opaque package-level data. They are not
    # assumed to be disposable or fully understood by this subtitle parser.
    segments = [{
        "owner": "OPAQUE_PACKAGE_PREFIX_PRESERVE",
        "kind": "unknown_preserve",
        "package_start": 0,
        "package_end_exclusive": indexed_start,
        "length": indexed_start,
        "sha256": sha256_bytes(package[:indexed_start]),
        "raw_hex": package[:indexed_start].hex(),
    }]

    for region in inv.get("understood_regions_sorted", []):
        start = int(region["start"])
        end = int(region["end_exclusive"])
        if start < 0 or end < start or end > indexed_size:
            raise SystemExit(f"Out-of-bounds inventory region: {region['name']}")
        absolute_start = indexed_start + start
        absolute_end = indexed_start + end
        raw = package[absolute_start:absolute_end]
        if len(raw) != end - start:
            raise SystemExit(f"Short source slice for {region['name']}")
        segments.append({
            "owner": region["name"],
            "kind": region["kind"],
            "package_start": absolute_start,
            "package_end_exclusive": absolute_end,
            "indexed_start": start,
            "indexed_end_exclusive": end,
            "length": end - start,
            "sha256": sha256_bytes(raw),
        })

    for gap in inv.get("unclassified_gaps", []):
        start = int(gap["start"])
        end = int(gap["end_exclusive"])
        if start < 0 or end < start or end > indexed_size:
            raise SystemExit("Out-of-bounds unclassified gap")
        absolute_start = indexed_start + start
        absolute_end = indexed_start + end
        raw = package[absolute_start:absolute_end]
        segments.append({
            "owner": "UNCLASSIFIED_INDEXED_BYTES_PRESERVE",
            "kind": "unknown_preserve",
            "package_start": absolute_start,
            "package_end_exclusive": absolute_end,
            "indexed_start": start,
            "indexed_end_exclusive": end,
            "length": end - start,
            "sha256": sha256_bytes(raw),
            "raw_hex": raw.hex(),
        })

    segments.sort(key=lambda item: (item["package_start"], item["package_end_exclusive"]))
    cursor = 0
    for segment in segments:
        start = segment["package_start"]
        end = segment["package_end_exclusive"]
        if start != cursor:
            relation = "overlap" if start < cursor else "uncovered gap"
            raise SystemExit(
                f"Ownership map {relation}: expected start {cursor}, got {start}"
            )
        if end < start:
            raise SystemExit(f"Negative segment length: {segment['owner']}")
        cursor = end
    if cursor != package_size:
        raise SystemExit(
            f"Ownership map incomplete: covered through {cursor}, package={package_size}"
        )

    unknown = [s for s in segments if s["kind"] == "unknown_preserve"]
    report = {
        "status": "BYTE_OWNERSHIP_MAP_COMPLETE",
        "source_package": SOURCE.name,
        "source_package_bytes": package_size,
        "source_package_sha256": actual_hash,
        "indexed_data_offset_in_package": indexed_start,
        "indexed_data_bytes": indexed_size,
        "segment_count": len(segments),
        "known_segment_count": len(segments) - len(unknown),
        "unknown_preserve_segment_count": len(unknown),
        "unknown_preserve_bytes": sum(s["length"] for s in unknown),
        "all_package_bytes_assigned_exactly_once": True,
        "unknown_segments": unknown,
        "segments": segments,
        "decoder_read_aliases": [
            {
                "table": t["table"],
                "package_read_end_exclusive": indexed_start + t["decoder_read_end_exclusive"],
                "declared_text_end_exclusive": indexed_start + t["text_end_exclusive"],
                "overshoot": t["final_entry_boundary_overshoot"],
                "note": "Diagnostic read extent only; does not transfer byte ownership.",
            }
            for t in inv["tables"] if t["final_entry_boundary_overshoot"] > 0
        ],
        "limitations": [
            "French subtitle payload and French subtitle CSV inventory only.",
            "Unknown bytes are preserved, not interpreted.",
            "The map proves interval coverage and source identity, not serializer correctness.",
            "No source/package/CSV bytes are modified.",
        ],
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("STATUS:", report["status"])
    print("Package bytes:", package_size)
    print("Segments:", len(segments), "| known:", report["known_segment_count"],
          "| unknown-preserve:", report["unknown_preserve_segment_count"])
    print("Unknown bytes preserved:", report["unknown_preserve_bytes"])
    for item in unknown:
        print(
            f"UNKNOWN {item['owner']}: package=[{item['package_start']},"
            f"{item['package_end_exclusive']}) bytes={item['length']} "
            f"sha256={item['sha256']} hex={item['raw_hex']}"
        )
    for alias in report["decoder_read_aliases"]:
        print(
            f"DECODER READ ALIAS table={alias['table']} "
            f"declared_end={alias['declared_text_end_exclusive']} "
            f"read_end={alias['package_read_end_exclusive']} "
            f"overshoot={alias['overshoot']}"
        )
    print("ALL PACKAGE BYTES ASSIGNED EXACTLY ONCE:",
          report["all_package_bytes_assigned_exactly_once"])
    print("Report:", OUTPUT)
    print("Read-only French byte ownership mapping complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
