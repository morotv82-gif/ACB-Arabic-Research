#!/usr/bin/env python3
"""Read-only dump and 16-byte grouping of the Forge directory cluster."""
from pathlib import Path
import json, hashlib

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" /
        "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood")
FORGE = GAME / "DataPC.forge"
ANCHOR = 1686
START = ANCHOR - 64
LENGTH = 1024
OUT = ROOT / "extracted" / "french_forge_directory_cluster_audit.json"
TARGET_IDS = ["eee06c17", "f6e06c17", "05cab0e4"]

def main():
    if not FORGE.is_file():
        raise SystemExit("ERROR: DataPC.forge not found at expected game path: " + str(FORGE))
    data = FORGE.read_bytes()
    end = min(len(data), START + LENGTH)
    chunk = data[START:end]
    records = []
    # Show 16-byte windows aligned to the observed first ID at absolute offset 1702.
    base = ANCHOR + 16
    first = base - ((base - START) % 16)
    for pos in range(first, end - 15, 16):
        b = data[pos:pos+16]
        records.append({
            "offset": pos,
            "hex": b.hex(),
            "field0_hex": b[0:4].hex(),
            "field0_u32_le": int.from_bytes(b[0:4], "little"),
            "field1_hex": b[4:8].hex(),
            "field1_u32_le": int.from_bytes(b[4:8], "little"),
            "field2_hex": b[8:12].hex(),
            "field2_u32_le": int.from_bytes(b[8:12], "little"),
            "field3_hex": b[12:16].hex(),
            "field3_u32_le": int.from_bytes(b[12:16], "little")
        })
    hits = {}
    for idhex in TARGET_IDS:
        needle = bytes.fromhex(idhex)
        positions, p = [], 0
        while True:
            p = data.find(needle, p)
            if p < 0: break
            positions.append(p); p += 1
        hits[idhex] = positions
    result = {
        "status": "FRENCH_FORGE_DIRECTORY_CLUSTER_AUDIT_COMPLETE",
        "forge_bytes": len(data),
        "forge_sha256": hashlib.sha256(data).hexdigest(),
        "dump_start": START,
        "dump_end": end,
        "anchor": ANCHOR,
        "raw_hex": chunk.hex(),
        "grouped_16_byte_windows": records,
        "target_id_occurrences": hits,
        "read_only": True,
        "warning": "16-byte grouping is a diagnostic view only; field meanings are not assumed."
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", result["status"])
    print("Forge bytes:", len(data), "| SHA256:", result["forge_sha256"])
    print("Dump:", START, "to", end, "| anchor:", ANCHOR)
    for r in records:
        print(r["offset"], r["hex"], "|", r["field0_u32_le"], r["field1_u32_le"], r["field2_u32_le"], r["field3_u32_le"])
    print("TARGET ID OCCURRENCES:")
    for k, v in hits.items():
        print(k, v)
    print("Report:", OUT)
    print("Read-only; no format semantics inferred.")
if __name__ == "__main__":
    main()
