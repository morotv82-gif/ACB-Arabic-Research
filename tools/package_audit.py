#!/usr/bin/env python3
"""Read-only structural audit for corrected ACB LocalizationPackage resources.

This tool does not decode or print game strings, modify source files, or serialize
packages. It records hashes and structural metadata only.
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE_DIR = ROOT / "source_corrected"
REPORT_DIR = ROOT / "extracted"
MARKER = bytes.fromhex("b5 89 83 d2")
EXPECTED = (
    "LocalizationPackage_English.bin",
    "LocalizationPackage_English_Subtitles.bin",
)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def audit(path: Path) -> dict:
    blob = path.read_bytes()
    markers = []
    pos = 0
    while True:
        pos = blob.find(MARKER, pos)
        if pos < 0:
            break
        markers.append(pos)
        pos += 1

    result = {
        "file": path.name,
        "size_bytes": len(blob),
        "sha256": sha256(path),
        "marker_offsets": markers,
        "status": "ERROR",
    }
    if len(markers) != 1:
        result["error"] = f"Expected exactly one indexed-data marker; found {len(markers)}"
        return result

    indexed_start = markers[0] + 8
    data = memoryview(blob)[indexed_start:]
    if len(data) < 6:
        result["error"] = "Indexed data header is truncated"
        return result

    max_index, fragment_count = struct.unpack_from(">HH", data, 0)
    if not fragment_count or fragment_count > 20000:
        result["error"] = "Fragment count outside conservative sanity bounds"
        return result

    descriptor_start = 4 + fragment_count * 4
    if descriptor_start + 2 > len(data):
        result["error"] = "Fragment table exceeds resource boundary"
        return result

    table_count = struct.unpack_from(">H", data, descriptor_start)[0]
    if not table_count or table_count > 1000:
        result["error"] = "Table count outside conservative sanity bounds"
        return result

    descriptors_start = descriptor_start + 2
    descriptors_end = descriptors_start + table_count * 12
    if descriptors_end > len(data):
        result["error"] = "Table descriptors exceed resource boundary"
        return result

    tables = []
    for index in range(table_count):
        first_id, text_offset, entries_offset = struct.unpack_from(
            ">III", data, descriptors_start + index * 12
        )
        tables.append({
            "table_index": index,
            "first_string_id": first_id,
            "text_offset": text_offset,
            "entries_offset": entries_offset,
            "text_offset_in_bounds": text_offset < len(data),
            "entries_header_in_bounds": entries_offset + 2 <= len(data),
        })

    result.update({
        "status": "STRUCTURE_SCANNED",
        "marker_offset": markers[0],
        "indexed_data_start": indexed_start,
        "indexed_data_size": len(data),
        "max_index_size": max_index,
        "fragment_count": fragment_count,
        "fragment_table_end_relative": descriptor_start,
        "table_count": table_count,
        "descriptors_start_relative": descriptors_start,
        "descriptors_end_relative": descriptors_end,
        "tables": tables,
        "limitations": [
            "No game strings are decoded or included in this report.",
            "Entry counts and text boundaries are not validated by this structural scan.",
            "This is not a parser/serializer round-trip test.",
        ],
    })
    return result


def main() -> int:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    results = []
    missing = []
    for filename in EXPECTED:
        path = SOURCE_DIR / filename
        if not path.is_file():
            missing.append(filename)
            continue
        try:
            results.append(audit(path))
        except (OSError, ValueError, struct.error) as exc:
            results.append({"file": filename, "status": "ERROR", "error": str(exc)})

    report = {
        "tool": "package_audit.py",
        "report_type": "metadata_only_structural_scan",
        "source_directory": str(SOURCE_DIR),
        "missing_expected_files": missing,
        "packages": results,
        "overall_status": (
            "SCANNED"
            if results and not missing and all(x.get("status") == "STRUCTURE_SCANNED" for x in results)
            else "INCOMPLETE_OR_ERRORS"
        ),
    }
    output = REPORT_DIR / "package_audit_report.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Report: {output}")
    print(f"Packages scanned: {len(results)}")
    print(f"Missing expected files: {len(missing)}")
    print(f"Overall status: {report['overall_status']}")
    for item in results:
        print(f"- {item['file']}: {item.get('status')}")

    return 0 if report["overall_status"] == "SCANNED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
