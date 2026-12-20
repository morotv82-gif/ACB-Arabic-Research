#!/usr/bin/env python3
"""Read-only comparison of the two 41-byte repeated-magic prefix blocks."""
from __future__ import annotations
import hashlib, json
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
OUT = ROOT / "extracted" / "french_prefix_block_comparison.json"
EXPECTED_SHA256 = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"
MAGIC = bytes.fromhex("33aafb5799fa0410")
CLASS_HASH_LE = bytes.fromhex("6f9c3c6e")
BLOCK = 41

class ProbeError(Exception): pass

def sha(b): return hashlib.sha256(b).hexdigest()

def main():
    if not SOURCE.is_file(): raise ProbeError(f"Missing payload: {SOURCE}")
    raw = SOURCE.read_bytes()
    if len(raw) != 140554 or sha(raw) != EXPECTED_SHA256:
        raise ProbeError("Baseline payload size/SHA mismatch")
    prefix = raw[:123]
    a, b, c = prefix[:BLOCK], prefix[BLOCK:2*BLOCK], prefix[2*BLOCK:]
    if a[:8] != MAGIC or b[:8] != MAGIC:
        raise ProbeError("Expected magic not found at offsets 0 and 41")
    diffs = [{"relative_offset": i, "absolute_offset_a": i,
              "absolute_offset_b": BLOCK+i, "a": f"{a[i]:02x}", "b": f"{b[i]:02x}"}
             for i in range(BLOCK) if a[i] != b[i]]
    common_prefix = 0
    while common_prefix < BLOCK and a[common_prefix] == b[common_prefix]:
        common_prefix += 1
    common_suffix = 0
    while common_suffix < BLOCK and a[BLOCK-1-common_suffix] == b[BLOCK-1-common_suffix]:
        common_suffix += 1
    words = []
    for base_name, block, base in (("block_a", a, 0), ("block_b", b, BLOCK), ("tail_c", c, 2*BLOCK)):
        entries = []
        for off in range(0, len(block)-3, 4):
            x = block[off:off+4]
            entries.append({"relative_offset": off, "absolute_offset": base+off,
                            "hex": x.hex(), "u32_le": int.from_bytes(x,"little"),
                            "u32_be": int.from_bytes(x,"big")})
        words.append({"segment": base_name, "length": len(block), "hex": block.hex(),
                      "u32_aligned_views": entries})
    name_start = c.find(b"LocalizationPackage")
    name_tail = c[name_start:] if name_start >= 0 else b""
    report = {
      "status":"PREFIX_BLOCK_COMPARISON_COMPLETE","read_only":True,
      "payload_sha256":sha(raw),"prefix_sha256":sha(prefix),
      "block_a_range":[0,41],"block_b_range":[41,82],"tail_c_range":[82,123],
      "block_a_hex":a.hex(),"block_b_hex":b.hex(),"tail_c_hex":c.hex(),
      "magic_offsets":[0,41],
      "common_prefix_bytes":common_prefix,"common_suffix_bytes":common_suffix,
      "identical_byte_positions":[i for i in range(BLOCK) if a[i]==b[i]],
      "different_byte_positions":[i for i in range(BLOCK) if a[i]!=b[i]],
      "differences":diffs,
      "tail_c_class_hash_candidate":{"offset":82,"hex":CLASS_HASH_LE.hex(),
        "matches_known_class_hash":c[:4]==CLASS_HASH_LE},
      "tail_c_name_offset_relative":name_start,
      "tail_c_name_fragment_hex":name_tail.hex(),
      "segments_word_views":words,
      "limits":[
        "The two 41-byte blocks are compared structurally only; no semantics are assigned.",
        "Four-byte aligned integer views are diagnostic and do not establish field boundaries.",
        "The 41-byte boundaries are based on observed repeated magic offsets, not a proven grammar.",
        "All source bytes remain unchanged; unknown prefix and tail regions must be preserved."
      ]
    }
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("STATUS:",report["status"])
    print("Block A [0,41):",a.hex())
    print("Block B [41,82):",b.hex())
    print("Tail C [82,123):",c.hex())
    print("Common prefix:",common_prefix,"bytes | common suffix:",common_suffix,"bytes")
    print("Different relative offsets:",report["different_byte_positions"])
    print("Class hash candidate at 82 matches:",c[:4]==CLASS_HASH_LE)
    print("Name fragment relative offset:",name_start,"hex:",name_tail.hex())
    print("Report:",OUT)
    print("Read-only block comparison complete.")
    return 0

if __name__=="__main__":
    try: raise SystemExit(main())
    except (ProbeError,OSError) as e: raise SystemExit(f"PREFIX BLOCK COMPARISON FAILED: {e}")
