#!/usr/bin/env python3
"""Independent audit of the French field-model manifest against raw source bytes.

Reads only the French subtitle BIN, French CSV, field-model JSON and ownership
map. It does not write or modify the package, CSV, model, or ownership report.
"""
from __future__ import annotations

import csv
import hashlib
import json
import struct
from pathlib import Path

from french_decode_validation import decode_fragments, decode_table

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
CSV_PATH = ROOT / "extracted" / "LocalizationPackage_French_Subtitles.csv"
MODEL_PATH = ROOT / "extracted" / "french_field_model.json"
OWNERSHIP_PATH = ROOT / "extracted" / "french_byte_ownership_map.json"
OUT = ROOT / "extracted" / "french_field_model_audit.json"
EXPECTED_SHA256 = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"
MARKER = bytes.fromhex("b58983d2")


class AuditError(Exception):
    pass


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AuditError(message)


def read_csv() -> dict[tuple[int, int], str]:
    result: dict[tuple[int, int], str] = {}
    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        require({"table", "string_id", "text"}.issubset(reader.fieldnames or []),
                "French CSV schema mismatch")
        for line, row in enumerate(reader, 2):
            key = (int(row["table"]), int(row["string_id"]))
            require(key not in result, f"Duplicate CSV key at line {line}: {key}")
            result[key] = row.get("text") or ""
    return result


def bounded(blob: bytes, start: int, length: int, label: str) -> bytes:
    require(start >= 0 and length >= 0 and start + length <= len(blob),
            f"Out-of-bounds {label}: start={start}, length={length}")
    return blob[start:start + length]


def main() -> int:
    for path in (SOURCE, CSV_PATH, MODEL_PATH, OWNERSHIP_PATH):
        require(path.is_file(), f"Required French-only input missing: {path}")

    package = SOURCE.read_bytes()
    require(len(package) == 140554, "Unexpected French source size")
    require(sha(package) == EXPECTED_SHA256, "French source SHA-256 mismatch")
    model = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    ownership = json.loads(OWNERSHIP_PATH.read_text(encoding="utf-8"))
    csv_rows = read_csv()

    require(model.get("status") == "FIELD_MODEL_PARSED", "Field model status is not parsed")
    require(model.get("source_bytes") == len(package), "Model source length mismatch")
    require(model.get("source_sha256") == sha(package), "Model source hash mismatch")
    require(ownership.get("status") == "BYTE_OWNERSHIP_MAP_COMPLETE",
            "Ownership map is not complete")
    require(ownership.get("source_package_sha256") == sha(package),
            "Ownership map source hash mismatch")

    marker_pos = package.find(MARKER)
    require(marker_pos >= 0 and package.find(MARKER, marker_pos + 1) < 0,
            "Marker missing or ambiguous")
    indexed_start = marker_pos + 8
    indexed = package[indexed_start:]
    require(model.get("marker_offset") == marker_pos, "Marker offset mismatch")
    require(model.get("indexed_data_offset") == indexed_start, "Indexed offset mismatch")
    require(model.get("indexed_data_bytes") == len(indexed), "Indexed length mismatch")

    max_index_size, fragment_count = struct.unpack_from(">HH", indexed, 0)
    fm = model["indexed_header"]
    require(fm["max_index_size"] == max_index_size, "max_index_size mismatch")
    require(fm["fragment_count"] == fragment_count, "Fragment count mismatch")
    require(fm["raw_hex"] == indexed[:4].hex(), "Indexed header raw bytes mismatch")

    frag_start = 4
    frag_end = frag_start + fragment_count * 4
    raw_fragments = bounded(indexed, frag_start, fragment_count * 4, "fragment table")
    fragments = decode_fragments(indexed, fragment_count)
    fragment_model = model["fragment_table"]
    require(fragment_model["count"] == fragment_count, "Fragment manifest count mismatch")
    require(fragment_model["indexed_start"] == frag_start, "Fragment start mismatch")
    require(fragment_model["indexed_end_exclusive"] == frag_end, "Fragment end mismatch")
    require(fragment_model["raw_sha256"] == sha(raw_fragments), "Fragment table hash mismatch")
    require(len(fragment_model["records"]) == fragment_count, "Fragment records count mismatch")
    for i, rec in enumerate(fragment_model["records"]):
        raw = raw_fragments[i * 4:(i + 1) * 4]
        right, left = struct.unpack(">HH", raw)
        require(rec["index"] == i, f"Fragment index mismatch at {i}")
        require((rec["right"], rec["left"]) == (right, left),
                f"Fragment fields mismatch at {i}")
        require(rec["raw_hex"] == raw.hex(), f"Fragment raw bytes mismatch at {i}")

    table_count = struct.unpack_from(">H", indexed, frag_end)[0]
    count_model = model["table_count"]
    require(count_model["value"] == table_count == 4, "Table count mismatch")
    require(count_model["indexed_start"] == frag_end, "Table-count start mismatch")
    require(count_model["indexed_end_exclusive"] == frag_end + 2,
            "Table-count end mismatch")
    require(count_model["raw_hex"] == indexed[frag_end:frag_end + 2].hex(),
            "Table-count raw bytes mismatch")
    descriptor_start = frag_end + 2
    descriptor_end = descriptor_start + table_count * 12
    raw_descriptors = bounded(indexed, descriptor_start, table_count * 12,
                              "descriptor array")
    descriptors = model["descriptors"]
    require(descriptors["count"] == table_count, "Descriptor count mismatch")
    require(descriptors["indexed_start"] == descriptor_start, "Descriptor start mismatch")
    require(descriptors["indexed_end_exclusive"] == descriptor_end,
            "Descriptor end mismatch")
    require(descriptors["raw_sha256"] == sha(raw_descriptors),
            "Descriptor array hash mismatch")

    require(len(model["tables"]) == table_count, "Table manifest count mismatch")
    seen_ids: set[int] = set()
    directory_ranges: list[tuple[int, int]] = []
    text_ranges: list[tuple[int, int]] = []
    verified_rows = 0
    table_summaries = []

    for ti, table in enumerate(model["tables"]):
        dpos = descriptor_start + ti * 12
        first_id, text_offset, entries_offset = struct.unpack_from(">III", indexed, dpos)
        desc = table["descriptor"]
        require(table["table"] == ti, f"Table ordering mismatch at {ti}")
        require(desc["first_string_id"] == first_id, f"Table {ti} first ID mismatch")
        require(desc["text_offset"] == text_offset, f"Table {ti} text offset mismatch")
        require(desc["entries_offset"] == entries_offset, f"Table {ti} entries offset mismatch")
        require(desc["raw_hex"] == indexed[dpos:dpos + 12].hex(),
                f"Table {ti} descriptor raw bytes mismatch")
        require(desc["absolute_package_offset"] == indexed_start + dpos,
                f"Table {ti} descriptor absolute offset mismatch")

        add_count, first_end = struct.unpack_from(">HH", indexed, entries_offset)
        record_count = add_count + 1
        directory_length = 4 + add_count * 4
        raw_directory = bounded(indexed, entries_offset, directory_length,
                                f"table {ti} directory")
        directory_end = entries_offset + directory_length
        directory = table["entry_directory"]
        require(directory["additional_count"] == add_count,
                f"Table {ti} additional count mismatch")
        require(directory["record_count"] == record_count,
                f"Table {ti} directory record count mismatch")
        require(directory["first_end_offset"] == first_end,
                f"Table {ti} first EndOffset mismatch")
        require(directory["indexed_start"] == entries_offset,
                f"Table {ti} directory start mismatch")
        require(directory["indexed_end_exclusive"] == directory_end,
                f"Table {ti} directory end mismatch")
        require(directory["absolute_package_start"] == indexed_start + entries_offset,
                f"Table {ti} absolute directory offset mismatch")
        require(directory["raw_sha256"] == sha(raw_directory),
                f"Table {ti} directory raw hash mismatch")
        require(len(directory["records"]) == record_count,
                f"Table {ti} directory manifest record count mismatch")

        ids: list[int] = []
        ends: list[int] = []
        for ri, rec in enumerate(directory["records"]):
            if ri == 0:
                sid = first_id
                end_offset = first_end
                raw_record = raw_directory[:4]
                require(rec.get("record_index") == 0, f"Table {ti} first record index mismatch")
                require(rec.get("string_id") == sid, f"Table {ti} first String ID mismatch")
            else:
                raw_record = raw_directory[4 + (ri - 1) * 4:8 + (ri - 1) * 4]
                id_offset, end_offset = struct.unpack(">HH", raw_record)
                sid = first_id + id_offset
                require(rec.get("record_index") == ri,
                        f"Table {ti} record index mismatch at {ri}")
                require(rec.get("id_offset") == id_offset,
                        f"Table {ti} ID offset mismatch at {ri}")
                require(rec.get("string_id") == sid,
                        f"Table {ti} first_id + id_offset mismatch at {ri}")
            require(rec.get("end_offset") == end_offset,
                    f"Table {ti} EndOffset mismatch at {ri}")
            require(rec.get("raw_hex") == raw_record.hex(),
                    f"Table {ti} raw directory record mismatch at {ri}")
            require(sid not in seen_ids, f"Duplicate String ID across tables: {sid}")
            seen_ids.add(sid)
            ids.append(sid)
            ends.append(end_offset)
            require((ti, sid) in csv_rows, f"Missing French CSV key {(ti, sid)}")

        require(all(a < b for a, b in zip(ids, ids[1:])),
                f"Table {ti} String IDs are not strictly increasing")
        require(all(a <= b for a, b in zip(ends, ends[1:])),
                f"Table {ti} EndOffsets are not monotonic")
        require(ids[0] == table["first_decoded_id"], f"Table {ti} first decoded ID mismatch")
        require(ids[-1] == table["last_decoded_id"], f"Table {ti} last decoded ID mismatch")
        require(len(ids) == table["decoded_rows"], f"Table {ti} decoded row count mismatch")
        require(table["all_ids_and_text_match_french_csv"] is True,
                f"Table {ti} CSV verification flag missing")
        decoded_rows = decode_table(
            indexed, first_id, text_offset, entries_offset,
            max_index_size, max_index_size * 255, fragments
        )
        require(len(decoded_rows) == len(ids), f"Table {ti} independent decode count mismatch")
        for row, sid in zip(decoded_rows, ids):
            require(row["string_id"] == sid, f"Table {ti} independently decoded ID mismatch")
            require(csv_rows.get((ti, sid)) == row["text"],
                    f"Independent French text decode mismatch at {(ti, sid)}")

        declared_length = ends[-1]
        text_raw = bounded(indexed, text_offset, declared_length, f"table {ti} text")
        text = table["encoded_text"]
        require(text["indexed_start"] == text_offset, f"Table {ti} text start mismatch")
        require(text["indexed_end_exclusive"] == text_offset + declared_length,
                f"Table {ti} text end mismatch")
        require(text["byte_length"] == declared_length, f"Table {ti} text length mismatch")
        require(text["raw_sha256"] == sha(text_raw), f"Table {ti} text hash mismatch")
        require(text["absolute_package_start"] == indexed_start + text_offset,
                f"Table {ti} absolute text offset mismatch")
        require(text["decoder_consumed_bytes"] >= declared_length,
                f"Table {ti} decoder extent is shorter than declared span")
        require(text["final_boundary_overshoot"] ==
                text["decoder_consumed_bytes"] - declared_length,
                f"Table {ti} overshoot arithmetic mismatch")

        directory_ranges.append((entries_offset, directory_end))
        text_ranges.append((text_offset, text_offset + declared_length))
        verified_rows += len(ids)
        table_summaries.append({
            "table": ti, "rows": len(ids), "first_id": ids[0], "last_id": ids[-1],
            "directory_bytes": directory_length, "text_bytes": declared_length,
            "overshoot": text["final_boundary_overshoot"],
        })

    require(seen_ids == {sid for _, sid in csv_rows},
            "Field-model String ID set differs from French CSV")
    require(verified_rows == len(csv_rows) == model["french_csv_rows_verified"] == 4925,
            "French CSV row total mismatch")

    for label, ranges in (("directory", directory_ranges), ("text", text_ranges)):
        ordered = sorted(ranges)
        require(all(a[1] <= b[0] for a, b in zip(ordered, ordered[1:])),
                f"Overlapping {label} ranges")
    require(directory_ranges == sorted(directory_ranges),
            "Entry directories are not in table order")
    require(text_ranges == sorted(text_ranges), "Text spans are not in table order")

    # Re-check every ownership slice against the actual package.
    ownership_segments = sorted(ownership["segments"], key=lambda s: s["package_start"])
    cursor = 0
    opaque_bytes = 0
    for seg in ownership_segments:
        start = int(seg["package_start"])
        end = int(seg["package_end_exclusive"])
        require(start == cursor, "Ownership intervals have a gap or overlap")
        raw = bounded(package, start, end - start, seg["owner"])
        require(len(raw) == int(seg["length"]), f"Ownership length mismatch: {seg['owner']}")
        require(sha(raw) == seg["sha256"], f"Ownership hash mismatch: {seg['owner']}")
        if "UNKNOWN" in str(seg["owner"]).upper() or "OPAQUE" in str(seg["owner"]).upper():
            opaque_bytes += len(raw)
        cursor = end
    require(cursor == len(package), "Ownership intervals do not cover complete package")
    require(len(ownership_segments) == 12, "Unexpected ownership segment count")
    require(opaque_bytes == 180, "Unknown/opaque preserve byte total mismatch")

    result = {
        "status": "FIELD_MODEL_AUDIT_PASSED",
        "source_bytes": len(package),
        "source_sha256": sha(package),
        "indexed_bytes": len(indexed),
        "fragment_count": fragment_count,
        "table_count": table_count,
        "french_csv_rows_verified": verified_rows,
        "table_summaries": table_summaries,
        "directory_ranges_nonoverlapping": True,
        "text_ranges_nonoverlapping": True,
        "all_directory_records_reconciled_to_raw_bytes": True,
        "all_descriptor_fields_reconciled_to_raw_bytes": True,
        "all_string_ids_reconciled_as_first_id_plus_id_offset": True,
        "all_4925_french_texts_independently_decoded_against_csv": True,
        "all_end_offsets_monotonic_and_in_bounds": True,
        "ownership_segments_verified": len(ownership_segments),
        "opaque_bytes_verified": opaque_bytes,
        "complete_package_coverage": True,
        "limitations": [
            "Independent read-only audit; no binary serialization was performed.",
            "French subtitle data only; no other language source was read.",
            "Passing this audit does not establish game acceptance or Arabic rendering.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", result["status"])
    print("Source bytes:", len(package), "| fragments:", fragment_count, "| tables:", table_count)
    for t in table_summaries:
        print(f"Table {t['table']}: rows={t['rows']} | IDs={t['first_id']}..{t['last_id']} "
              f"| directory={t['directory_bytes']} | text={t['text_bytes']} "
              f"| overshoot={t['overshoot']}")
    print("French CSV rows verified:", verified_rows)
    print("Ownership segments:", len(ownership_segments), "| opaque bytes:", opaque_bytes)
    print("ALL RAW FIELDS/IDS/OFFSETS RECONCILED:", True)
    print("ALL FRENCH TEXTS INDEPENDENTLY DECODED:", True)
    print("Report:", OUT)
    print("Read-only independent field-model audit complete; no serializer invoked.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AuditError, KeyError, TypeError, ValueError, struct.error) as exc:
        raise SystemExit(f"AUDIT FAILED: {exc}")
