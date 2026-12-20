#!/usr/bin/env python3
"""One-pass read-only whole-Forge scan using the current audited Arabic replacement projection."""
from pathlib import Path
import json, hashlib, re, mmap, struct

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" /
        "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood")
FORGE = GAME / "DataPC.forge"
CORR = ROOT / "extracted" / "french_forge_global_directory_correlation.json"
SIM = ROOT / "extracted" / "arabic_forge_replacement_impact_preflight.json"
REC_AUDIT = ROOT / "extracted" / "french_directory_record_byte_audit.json"
OUT = ROOT / "extracted" / "arabic_whole_forge_offset_reference_scan.json"
CHUNK = 16 * 1024 * 1024

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def main():
    for p in (FORGE, CORR, SIM, REC_AUDIT):
        if not p.is_file():
            raise SystemExit("ERROR: missing " + str(p))
    corr = json.loads(CORR.read_text(encoding="utf-8"))
    sim = json.loads(SIM.read_text(encoding="utf-8"))
    audit = json.loads(REC_AUDIT.read_text(encoding="utf-8"))
    digest = sha256(FORGE)
    if digest != corr.get("forge_sha256") or digest != sim.get("source_report_forge_sha256") or digest != audit.get("forge_sha256"):
        raise SystemExit("ERROR: Forge SHA mismatch between source reports")
    if sim.get("status") != "ARABIC_FORGE_REPLACEMENT_IMPACT_PREFLIGHT_COMPLETE" or not sim.get("read_only"):
        raise SystemExit("ERROR: Arabic replacement preflight is not complete/read-only")
    if sim.get("candidate_sha256") is None or sim.get("candidate_bytes") is None:
        raise SystemExit("ERROR: Arabic candidate identity missing from preflight")
    resources = sim.get("projected_resources", [])
    if len(resources) != 56 or audit.get("records_verified") != 56:
        raise SystemExit("ERROR: expected 56 validated resources and 56 raw directory records")
    headers = corr.get("resource_headers", [])
    unlinked = sim.get("unlinked_resource_headers", [])
    value_labels = {}
    def add(value, label):
        if not isinstance(value, int) or value < 0 or value > 0xffffffff:
            return
        value_labels.setdefault(struct.pack("<I", value), []).append(label)
    for r in resources:
        name = r["name"]
        for field in ("original_start", "original_end", "projected_start", "projected_end"):
            add(r[field], name + ":" + field)
    for h in unlinked:
        add(h["start"], h["name"] + ":original_start_unlinked")
        add(h["projected_start"], h["name"] + ":projected_start_unlinked")
    if not value_labels:
        raise SystemExit("ERROR: no offset values prepared")
    alternatives = b"|".join(re.escape(k) for k in sorted(value_labels))
    pattern = re.compile(alternatives)
    hits = {k: [] for k in value_labels}
    total = 0
    file_size = FORGE.stat().st_size
    # mmap-backed regex runs in native code; overlapping chunk boundary is 3 bytes.
    with FORGE.open("rb") as f:
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            for match in pattern.finditer(mm):
                pos = match.start()
                key = match.group(0)
                hits[key].append(pos)
                total += 1
    record_ranges = [(x["record_offset"], x["record_offset"] + 16, x["resource"])
                     for x in audit.get("records", [])]
    header_positions = {h["start"]: h["name"] for h in headers}
    target = sim["target"]
    target_row = next(x for x in resources if x["name"] == target)
    target_lo, target_hi = target_row["original_start"], target_row["original_end"]
    summaries = []
    for key, labels in value_labels.items():
        positions = hits[key]
        details = []
        for pos in positions:
            where = "outside_known_directory_records"
            for lo, hi, name in record_ranges:
                if lo <= pos < hi:
                    where = "inside_directory_record:" + name
                    break
            if pos in header_positions:
                where += "|resource_header_start:" + header_positions[pos]
            if target_lo <= pos < target_hi:
                where += "|inside_original_target_resource"
            details.append({"file_offset": pos, "region": where})
        summaries.append({
            "value_u32": struct.unpack("<I", key)[0],
            "value_hex_le": key.hex(),
            "labels": labels,
            "occurrence_count": len(positions),
            "occurrences": details
        })
    summaries.sort(key=lambda x: (x["value_u32"], x["labels"]))
    result = {
        "status": "ARABIC_WHOLE_FORGE_OFFSET_REFERENCE_SCAN_COMPLETE",
        "read_only": True, "forge_bytes": file_size, "forge_sha256": digest,
        "scan_scope": "entire DataPC.forge; every byte position",
        "resource_count": len(resources), "unlinked_header_count": len(unlinked),
        "unique_offset_values": len(value_labels), "total_occurrences": total,
        "values_with_no_hits": sum(1 for x in summaries if x["occurrence_count"] == 0),
        "values_with_one_hit": sum(1 for x in summaries if x["occurrence_count"] == 1),
        "values_with_multiple_hits": sum(1 for x in summaries if x["occurrence_count"] > 1),
        "values": summaries,
        "interpretation_limits": [
            "A byte-pattern occurrence is not proof that the bytes are a pointer or active reference.",
            "The scan covers old and projected resource starts/ends, including unlinked header starts; it does not discover arbitrary unknown offset formats.",
            "The scan does not validate checksums, hashes, signatures, compression metadata, or runtime behavior.",
            "No Forge bytes are changed."
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", result["status"])
    print("Forge bytes scanned:", file_size)
    print("Unique offset values:", len(value_labels), "| total occurrences:", total)
    print("Values with no hits:", result["values_with_no_hits"])
    print("Values with one hit:", result["values_with_one_hit"])
    print("Values with multiple hits:", result["values_with_multiple_hits"])
    for x in summaries:
        if x["occurrence_count"] != 1:
            print("OFFSET", x["value_u32"], "| labels:", ";".join(x["labels"]),
                  "| hits:", x["occurrence_count"], "| positions:", x["occurrences"][:12])
    print("Report:", OUT)
    print("Read-only; no Forge changes.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
