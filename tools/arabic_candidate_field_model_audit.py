#!/usr/bin/env python3
"""Independent read-only audit of the serialized Arabic candidate.

Verifies raw package framing, prefix-length correlation, fragment/table
structures, directory bounds, row IDs, and all Arabic CSV strings. It does
not write the candidate or modify DataPC.forge.
"""
from __future__ import annotations
import csv, hashlib, json, struct
from pathlib import Path
from french_decode_validation import MARKER, decode_fragments, decode_table

ROOT = Path.home() / "ACB_AR_WORK"
CANDIDATE = ROOT / "roundtrip_tests" / "Arabic_Translation_Compressed_Candidate.bin"
REPORT = ROOT / "roundtrip_tests" / "Arabic_Translation_Compressed_Candidate.json"
ARABIC = ROOT / "github" / "Arabic_Translation_Full.csv"
OUT = ROOT / "roundtrip_tests" / "Arabic_Candidate_Field_Audit.json"
EXPECTED_SHA = "a5043442b31257449c192e122bc23d302ed729354ad4c2c5349d1d7765141563"
RESOURCE_NAME = b"LocalizationPackage_French_Subtitles"
TAIL_BYTES = 16

class AuditError(Exception): pass
def need(ok, msg):
    if not ok: raise AuditError(msg)
def sha(b): return hashlib.sha256(b).hexdigest()
def read_csv():
    rows = {}
    with ARABIC.open("r", encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        need({"table", "string_id", "arabic_text"}.issubset(rd.fieldnames or []),
             "Arabic CSV schema mismatch")
        for line, r in enumerate(rd, 2):
            key = (int(r["table"]), int(r["string_id"]))
            need(key not in rows, f"duplicate Arabic key at line {line}: {key}")
            rows[key] = r.get("arabic_text") or ""
    return rows

def main():
    for p in (CANDIDATE, REPORT, ARABIC):
        need(p.is_file(), f"required input missing: {p}")
    raw = CANDIDATE.read_bytes()
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    arabic = read_csv()
    need(report.get("status") == "ARABIC_COMPRESSED_CANDIDATE_ROUNDTRIP_VERIFIED",
         "candidate report status mismatch")
    need(len(raw) == 207718 == report.get("candidate_bytes"), "candidate byte length mismatch")
    digest = sha(raw)
    need(digest == EXPECTED_SHA == report.get("candidate_sha256"),
         "candidate SHA-256 mismatch")
    need(len(arabic) == 4925 == report.get("rows_verified"), "Arabic CSV/report row count mismatch")
    marker = raw.find(MARKER)
    need(marker >= 0 and raw.find(MARKER, marker + 1) < 0, "marker missing or ambiguous")
    indexed_start = marker + 8
    need(indexed_start == 164, "unexpected indexed-data start")
    indexed_len = struct.unpack_from("<I", raw, marker + 4)[0]
    need(indexed_len == len(raw) - indexed_start - TAIL_BYTES,
         "embedded indexed length does not match package framing")
    name_pos = raw.find(RESOURCE_NAME, 0, marker)
    need(name_pos >= 8 and raw.find(RESOURCE_NAME, name_pos + 1, marker) < 0,
         "resource name anchor missing or ambiguous")
    field_pos = name_pos - 8
    correlated = struct.unpack_from("<I", raw, field_pos)[0]
    need(correlated == 33 + indexed_len, "correlated prefix invariant failed")
    tail = raw[-TAIL_BYTES:]
    indexed = raw[indexed_start:-TAIL_BYTES]
    need(len(indexed) == indexed_len, "indexed slice length mismatch")
    need(len(indexed) >= 6, "indexed region too short")
    max_index, fragment_count = struct.unpack_from(">HH", indexed, 0)
    need(fragment_count == report.get("fragment_count") == 15681, "fragment count mismatch")
    fragments = decode_fragments(indexed, fragment_count)
    table_pos = 4 + fragment_count * 4
    need(table_pos + 2 <= len(indexed), "fragment table exceeds indexed region")
    table_count = struct.unpack_from(">H", indexed, table_pos)[0]
    need(table_count == report.get("table_count") == 5, "table count mismatch")
    desc_start = table_pos + 2
    desc_end = desc_start + table_count * 12
    need(desc_end <= len(indexed), "descriptor array exceeds indexed region")
    directories, texts, ids_seen = [], [], set()
    verified = 0
    summaries = []
    previous_dir_end = desc_end
    previous_text_end = 0
    for ti in range(table_count):
        first_id, text_offset, entries_offset = struct.unpack_from(">III", indexed, desc_start + ti * 12)
        need(desc_end <= entries_offset < len(indexed), f"table {ti} directory offset out of bounds")
        need(0 <= text_offset < len(indexed), f"table {ti} text offset out of bounds")
        add_count, first_end = struct.unpack_from(">HH", indexed, entries_offset)
        count = add_count + 1
        dir_end = entries_offset + 4 + add_count * 4
        need(dir_end <= len(indexed), f"table {ti} directory exceeds indexed region")
        need(entries_offset >= previous_dir_end, f"table {ti} directory overlaps prior directory")
        ends, ids = [first_end], [first_id]
        for ri in range(1, count):
            id_delta, end_offset = struct.unpack_from(">HH", indexed, entries_offset + 4 + (ri-1)*4)
            ids.append(first_id + id_delta)
            ends.append(end_offset)
        need(all(a < b for a,b in zip(ids, ids[1:])), f"table {ti} IDs not strictly increasing")
        need(all(a <= b for a,b in zip(ends, ends[1:])), f"table {ti} EndOffsets not monotonic")
        text_len = ends[-1]
        need(text_len > 0 and text_offset + text_len <= len(indexed),
             f"table {ti} text span out of bounds")
        need(text_offset >= previous_text_end, f"table {ti} text overlaps prior table text")
        decoded = decode_table(indexed, first_id, text_offset, entries_offset,
                               max_index, max_index * 255, fragments)
        need(len(decoded) == count, f"table {ti} decoded row count mismatch")
        for row, sid in zip(decoded, ids):
            key = (ti, sid)
            # Output tables 2 and 3 both originate from source CSV table 2.
            source_key = (3, sid) if ti == 4 else ((2, sid) if ti in (2, 3) else (ti, sid))
            need(source_key in arabic, f"decoded key absent from Arabic CSV: {source_key}")
            need(row["string_id"] == sid, f"decoded ID mismatch in output table {ti}")
            need(row["text"] == arabic[source_key], f"Arabic text mismatch at {source_key}")
            need(source_key not in ids_seen, f"duplicate Arabic source key: {source_key}")
            ids_seen.add(source_key)
            verified += 1
        directories.append((entries_offset, dir_end))
        texts.append((text_offset, text_offset + text_len))
        previous_dir_end = dir_end
        previous_text_end = text_offset + text_len
        summaries.append({"table":ti, "rows":count, "first_id":ids[0],
                          "last_id":ids[-1], "directory_bytes":dir_end-entries_offset,
                          "text_bytes":text_len})
    need(ids_seen == set(arabic), "decoded Arabic key set differs from CSV")
    need(verified == 4925, "not all 4925 Arabic rows verified")
    need(all(a[1] <= b[0] for a,b in zip(sorted(directories), sorted(directories)[1:])),
         "directory ranges overlap")
    need(all(a[1] <= b[0] for a,b in zip(sorted(texts), sorted(texts)[1:])),
         "text ranges overlap")
    need(report.get("opaque_tail_hex_preserved") == tail.hex(), "opaque tail differs from writer report")
    result = {
        "status":"ARABIC_CANDIDATE_FIELD_AUDIT_PASSED",
        "candidate_bytes":len(raw), "candidate_sha256":digest,
        "indexed_start":indexed_start, "indexed_bytes":indexed_len,
        "correlated_prefix_field_offset":field_pos,
        "correlated_prefix_field_value":correlated,
        "prefix_invariant_33_plus_indexed_length":True,
        "fragment_count":fragment_count, "table_count":table_count,
        "arabic_rows_independently_decoded":verified,
        "opaque_tail_bytes_preserved":len(tail),
        "directory_ranges_nonoverlapping":True, "text_ranges_nonoverlapping":True,
        "tables":summaries,
        "limitations":[
            "Read-only candidate audit; no Forge bytes were read or modified.",
            "The observed prefix-field arithmetic relation does not prove its semantic meaning.",
            "Passing does not prove Forge metadata replacement correctness or game acceptance.",
            "Arabic font coverage, shaping, BiDi and RTL rendering remain unverified."
        ]
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", result["status"])
    print("Candidate bytes:",len(raw),"| SHA-256:",digest)
    print("Indexed bytes:",indexed_len,"| fragments:",fragment_count,"| tables:",table_count)
    print("Correlated prefix field:",field_pos,"=",correlated,"| invariant:",True)
    for t in summaries:
        print("TABLE",t["table"],"| rows:",t["rows"],"| IDs:",t["first_id"],"..",t["last_id"],
              "| directory:",t["directory_bytes"],"| text:",t["text_bytes"])
    print("Arabic rows independently decoded:",verified)
    print("Opaque tail preserved:",len(tail),"bytes")
    print("Directory/text ranges nonoverlapping:",True)
    print("Report:",OUT)
    print("Read-only; no Forge changes.")
if __name__ == "__main__":
    try: main()
    except (AuditError, KeyError, TypeError, ValueError, struct.error, OSError) as e:
        raise SystemExit("ARABIC CANDIDATE AUDIT FAILED: " + str(e))
