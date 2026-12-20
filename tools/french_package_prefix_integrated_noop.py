#!/usr/bin/env python3
"""Integrate the field-regenerated French Subtitles prefix with the untouched suffix.

The tool validates the prefix against the exact extracted French Subtitles BIN,
reconstructs the prefix from anchored fields, appends the original bytes from
the indexed marker onward, and requires complete package byte identity.
No game/Forge/source package is modified.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SURVEY = ROOT / "extracted" / "french_forge_resource_prefix_survey.json"
AUDIT = ROOT / "extracted" / "french_prefix_anchored_layout_audit.json"
PREFIX_AUDIT = ROOT / "roundtrip_tests" / "french_prefix_noop_field_writer.json"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
OUT_BIN = ROOT / "roundtrip_tests" / "french_package_prefix_integrated_noop.bin"
OUT_JSON = ROOT / "roundtrip_tests" / "french_package_prefix_integrated_noop.json"
CLASS_HASH = bytes.fromhex("6f9c3c6e")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    for p in (SURVEY, AUDIT, PREFIX_AUDIT, SOURCE):
        if not p.is_file():
            raise SystemExit(f"Missing prerequisite: {p}")
    survey = json.loads(SURVEY.read_text(encoding="utf-8"))
    audit = json.loads(AUDIT.read_text(encoding="utf-8"))
    prefix_audit = json.loads(PREFIX_AUDIT.read_text(encoding="utf-8"))
    if not audit.get("all_anchored_checks_pass") or not prefix_audit.get("all_prefixes_byte_identical"):
        raise SystemExit("Prerequisite anchored/prefix no-op checks have not passed.")
    source = SOURCE.read_bytes()
    if len(source) < 164:
        raise SystemExit("French Subtitles package is unexpectedly short.")

    items = [
        item for forge in survey.get("forge_files", [])
        for item in forge.get("resources", [])
        if item.get("resource_name") == "LocalizationPackage_French_Subtitles"
        and item.get("status") == "FRENCH_MARKER_FOUND"
    ]
    if len(items) != 1:
        raise SystemExit(f"Expected one French Subtitles survey entry; found {len(items)}")
    item = items[0]
    prefix = bytes.fromhex(item["prefix_0_123_hex"]) + bytes.fromhex(item["prefix_123_to_marker_hex"])
    marker = item["marker_positions_relative_to_payload_start"][0]
    if marker != len(prefix):
        raise SystemExit(f"Marker/prefix boundary mismatch: marker={marker}, prefix={len(prefix)}")
    if source[:marker] != prefix:
        raise SystemExit("Survey prefix is not byte-identical to the extracted French Subtitles package prefix.")
    if sha(source[:marker]) != item["package_prefix_sha256"]:
        raise SystemExit("Survey prefix SHA-256 does not match the extracted package.")

    name = item["resource_name"]
    row = next((r for r in audit["resources"] if r["resource"] == name), None)
    if row is None:
        raise SystemExit("Missing anchored layout row for French Subtitles.")
    ns, ne = row["name_start"], row["name_end_exclusive"]
    name_bytes = name.encode("ascii")
    if source[ns:ne] != name_bytes:
        raise SystemExit("Source name anchor does not match expected French resource name.")
    leading = source[:ns-12]
    unknown_u32 = source[ns-8:ns-4]
    post_name_pattern = source[ne:ne+2]
    opaque_tail = source[ne+10:marker]
    forge_id = bytes.fromhex(item["resource_header_candidate_id_raw_hex"])
    rebuilt_prefix = (
        leading + CLASS_HASH + unknown_u32
        + len(name_bytes).to_bytes(4, "little") + name_bytes
        + post_name_pattern + forge_id + CLASS_HASH + opaque_tail
    )
    if len(rebuilt_prefix) != marker:
        raise SystemExit(f"Rebuilt prefix length {len(rebuilt_prefix)} != marker offset {marker}")

    original_suffix = source[marker:]
    rebuilt_package = rebuilt_prefix + original_suffix
    if len(rebuilt_package) != len(source):
        raise SystemExit("Rebuilt package length differs from source.")
    if rebuilt_package != source:
        mismatch = next((i for i, (a, b) in enumerate(zip(source, rebuilt_package)) if a != b), None)
        raise SystemExit(f"FULL PACKAGE NO-OP MISMATCH at byte {mismatch}")

    OUT_BIN.parent.mkdir(parents=True, exist_ok=True)
    OUT_BIN.write_bytes(rebuilt_package)
    result = {
        "status": "FRENCH_PACKAGE_PREFIX_INTEGRATED_NOOP_VERIFIED",
        "source_bytes": len(source),
        "output_bytes": len(rebuilt_package),
        "source_sha256": sha(source),
        "output_sha256": sha(rebuilt_package),
        "marker_offset": marker,
        "rebuilt_prefix_bytes": len(rebuilt_prefix),
        "untouched_suffix_bytes": len(original_suffix),
        "prefix_byte_identical": rebuilt_prefix == source[:marker],
        "suffix_byte_identical": original_suffix == source[marker:],
        "full_package_byte_identical": rebuilt_package == source,
        "output_path": str(OUT_BIN),
        "limitations": [
            "The indexed payload and all bytes from the marker onward are copied unchanged from the original French Subtitles BIN.",
            "This validates integration of the rebuilt prefix with the untouched suffix only.",
            "No text content, indexed tables, Forge header, or game files are modified.",
            "This does not test changed strings, changed payload lengths, Forge repacking, or in-game acceptance.",
        ],
    }
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", result["status"])
    print("Source/output bytes:", len(source), "/", len(rebuilt_package))
    print("Source SHA-256:", result["source_sha256"])
    print("Output SHA-256:", result["output_sha256"])
    print("Rebuilt prefix:", len(rebuilt_prefix), "| untouched suffix:", len(original_suffix))
    print("PREFIX BYTE-IDENTICAL:", result["prefix_byte_identical"])
    print("SUFFIX BYTE-IDENTICAL:", result["suffix_byte_identical"])
    print("FULL PACKAGE BYTE-IDENTICAL:", result["full_package_byte_identical"])
    print("Output:", OUT_BIN)
    print("Report:", OUT_JSON)
    print("Prefix-integrated full-package no-op complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
