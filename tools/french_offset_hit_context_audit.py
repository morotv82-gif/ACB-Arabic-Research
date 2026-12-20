#!/usr/bin/env python3
"""Classify whole-Forge offset byte hits against known LocalizationPackage spans."""
from pathlib import Path
import json, hashlib

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" /
        "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood")
FORGE = GAME / "DataPC.forge"
SCAN = ROOT / "extracted" / "french_whole_forge_offset_reference_scan.json"
CORR = ROOT / "extracted" / "french_forge_global_directory_correlation.json"
OUT = ROOT / "extracted" / "french_offset_hit_context_audit.json"

def sha256(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()

def main():
    for p in (FORGE,SCAN,CORR):
        if not p.is_file(): raise SystemExit("ERROR: missing "+str(p))
    scan=json.loads(SCAN.read_text(encoding="utf-8"))
    corr=json.loads(CORR.read_text(encoding="utf-8"))
    digest=sha256(FORGE)
    if digest != scan.get("forge_sha256") or digest != corr.get("forge_sha256"):
        raise SystemExit("ERROR: Forge SHA mismatch")
    spans=[]
    for e in corr.get("validated_directory_entries",[]):
        spans.append((e["resource_start"],e["directory_end_offset"],e["name"]))
    spans.sort()
    def owner(pos):
        found=[name for lo,hi,name in spans if lo <= pos < hi]
        return found if found else []
    result=[]
    with FORGE.open("rb") as f:
        for item in scan.get("values",[]):
            # Only original values with multiple hits merit contextual triage.
            labels=item.get("labels",[])
            if not any(":original_" in x or "_unlinked" in x for x in labels):
                continue
            if item.get("occurrence_count",0) < 2:
                continue
            rows=[]
            for hit in item.get("occurrences",[]):
                pos=hit["file_offset"]
                owners=owner(pos)
                f.seek(max(0,pos-12)); before=f.read(min(12,pos))
                f.seek(pos+4); after=f.read(12)
                rows.append({
                    "file_offset":pos,
                    "inside_known_resource":bool(owners),
                    "containing_resources":owners,
                    "directory_record_region":hit.get("region",""),
                    "context_hex_before_12":before.hex(),
                    "matched_value_hex_le":item["value_hex_le"],
                    "context_hex_after_12":after.hex()
                })
            result.append({
                "value_u32":item["value_u32"],
                "labels":labels,
                "occurrence_count":item["occurrence_count"],
                "hits_inside_known_resources":sum(1 for x in rows if x["inside_known_resource"]),
                "hits_outside_known_resources":sum(1 for x in rows if not x["inside_known_resource"]),
                "occurrences":rows
            })
    result.sort(key=lambda x:(-x["occurrence_count"],x["value_u32"]))
    output={
        "status":"FRENCH_OFFSET_HIT_CONTEXT_AUDIT_COMPLETE",
        "read_only":True,"forge_sha256":digest,
        "known_resource_spans":len(spans),
        "multi_hit_original_values_reviewed":len(result),
        "values":result,
        "limits":[
            "Only the 56 known directory-linked LocalizationPackage spans are classified.",
            "A match inside a resource may be payload coincidence or a genuine reference.",
            "A match outside known LocalizationPackage spans may belong to another resource or metadata region.",
            "No file bytes are modified; this is triage, not proof of pointer semantics."
        ]
    }
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(output,indent=2)+"\n",encoding="utf-8")
    print("STATUS:",output["status"])
    print("Multi-hit original values reviewed:",len(result))
    for x in result:
        print("VALUE",x["value_u32"],"| occurrences:",x["occurrence_count"],
              "| inside known resources:",x["hits_inside_known_resources"],
              "| outside:",x["hits_outside_known_resources"],
              "| labels:",";".join(x["labels"]))
        for h in x["occurrences"]:
            print(" HIT",h["file_offset"],"|",",".join(h["containing_resources"]) or "OUTSIDE_KNOWN_SPANS",
                  "| before:",h["context_hex_before_12"],"| after:",h["context_hex_after_12"])
    print("Report:",OUT)
    print("Read-only; no Forge changes.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
