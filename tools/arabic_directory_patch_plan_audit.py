#!/usr/bin/env python3
"""Read-only Arabic replacement audit for all observed Forge directory records."""
from pathlib import Path
import json, hashlib, struct

ROOT = Path.home() / "ACB_AR_WORK"
GAME = (Path.home() / "storage" / "shared" / "Download" / "1DMP" / "General" /
        "Assassins-Creed-Brotherhood-apkvision" / "Assassins Creed Brotherhood")
FORGE = GAME / "DataPC.forge"
CANDIDATE = ROOT / "roundtrip_tests" / "Arabic_Translation_Compressed_Candidate.bin"
CORR = ROOT / "extracted" / "french_forge_global_directory_correlation.json"
PREFLIGHT = ROOT / "extracted" / "arabic_forge_replacement_impact_preflight.json"
OUT = ROOT / "extracted" / "arabic_directory_patch_plan_audit.json"
TARGET = "LocalizationPackage_French_Subtitles"
ENTRY_SIZE = 16
FIXED_OVERHEAD = 440

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()

def fail(s): raise SystemExit("ERROR: "+s)

def main():
    for p in (FORGE,CANDIDATE,CORR,PREFLIGHT):
        if not p.is_file(): fail("missing "+str(p))
    corr=json.loads(CORR.read_text())
    sim=json.loads(PREFLIGHT.read_text())
    forge_sha=sha(FORGE); cand_sha=sha(CANDIDATE)
    if forge_sha != corr.get("forge_sha256") or forge_sha != sim.get("source_report_forge_sha256"):
        fail("Forge SHA mismatch across source reports")
    if sim.get("status")!="ARABIC_FORGE_REPLACEMENT_IMPACT_PREFLIGHT_COMPLETE" or not sim.get("read_only"):
        fail("Arabic preflight is not complete/read-only")
    if cand_sha != sim.get("candidate_sha256") or CANDIDATE.stat().st_size != sim.get("candidate_bytes"):
        fail("candidate identity differs from preflight")
    projected=sim.get("projected_resources",[])
    entries=corr.get("validated_directory_entries",[])
    by_name={}
    for e in entries:
        if e["name"] in by_name: fail("duplicate directory entry for "+e["name"])
        by_name[e["name"]]=e
    proj_by_name={}
    for p in projected:
        if p["name"] in proj_by_name: fail("duplicate projected resource "+p["name"])
        proj_by_name[p["name"]]=p
    if len(entries)!=56 or len(projected)!=56:
        fail("expected 56 correlated directory entries and projected resources; got %d and %d"%(len(entries),len(projected)))
    if set(by_name)!=set(proj_by_name):
        fail("directory/projected resource name sets differ")
    growth=CANDIDATE.stat().st_size - (next(x for x in projected if x["name"]==TARGET)["original_end"]-next(x for x in projected if x["name"]==TARGET)["original_start"]-444)
    # Validate the target package size independently against the known resource span.
    target=by_name.get(TARGET)
    if target is None: fail("replacement target missing from directory")
    candidate_size=CANDIDATE.stat().st_size
    old_package=target["package_bytes_from_size_field"]
    if candidate_size-old_package != sim.get("candidate_growth_bytes"):
        fail("candidate growth differs from preflight")
    rows=[]; errors=[]
    with FORGE.open("rb") as f:
        for name,e in sorted(by_name.items(),key=lambda kv:kv[1]["directory_entry_offset"]):
            p=proj_by_name[name]; off=e["directory_entry_offset"]
            if off<0 or off+ENTRY_SIZE>2*1024*1024:
                errors.append(name+": invalid directory record range"); continue
            f.seek(off); raw=f.read(ENTRY_SIZE)
            if len(raw)!=ENTRY_SIZE: errors.append(name+": truncated record"); continue
            rid=raw[:4].hex()
            size,end,reserved=struct.unpack("<III",raw[4:16])
            if rid!=e["resource_id_hex"]: errors.append(name+": record ID mismatch")
            if size!=e["directory_size_field"] or end!=e["directory_end_offset"]:
                errors.append(name+": raw directory values differ from correlation")
            if end-(size+FIXED_OVERHEAD)!=p["original_start"]:
                errors.append(name+": original start arithmetic mismatch")
            is_target=(name==TARGET)
            expected_size=candidate_size+4 if is_target else size
            expected_end=p["projected_end"]
            if expected_end-(expected_size+FIXED_OVERHEAD)!=p["projected_start"]:
                errors.append(name+": projected directory arithmetic mismatch")
            rows.append({
                "resource":name,"entry_offset":off,"id_hex":rid,
                "old_size":size,"new_size":expected_size,
                "old_end":end,"new_end":expected_end,
                "size_field_changed":expected_size!=size,
                "end_field_changed":expected_end!=end,
                "reserved_u32":reserved,
                "projected_start":p["projected_start"],
                "projected_end":p["projected_end"]
            })
    changed_sizes=sum(x["size_field_changed"] for x in rows)
    changed_ends=sum(x["end_field_changed"] for x in rows)
    result={
      "status":"ARABIC_DIRECTORY_PATCH_PLAN_AUDIT_PASSED" if not errors and len(rows)==56 else "ARABIC_DIRECTORY_PATCH_PLAN_AUDIT_FAILED",
      "read_only":True,"forge_sha256":forge_sha,"candidate_sha256":cand_sha,
      "forge_bytes":FORGE.stat().st_size,"candidate_bytes":candidate_size,
      "candidate_growth_bytes":sim.get("candidate_growth_bytes"),
      "records_verified":len(rows),"records_expected":56,
      "directory_size_fields_to_change":changed_sizes,
      "directory_end_fields_to_change":changed_ends,
      "patch_plan":rows,"errors":errors,
      "limits":[
       "Validates only the 16-byte directory records and the observed size/end arithmetic.",
       "Does not identify or update unknown offset tables, hashes, checksums, signatures, or compression metadata.",
       "Does not prove that a five-table package is accepted by the game.",
       "No Forge bytes are modified."
      ]
    }
    OUT.parent.mkdir(parents=True,exist_ok=True); OUT.write_text(json.dumps(result,indent=2)+"\n")
    print("STATUS:",result["status"])
    print("Directory records:",len(rows),"/ 56")
    print("Candidate growth:",result["candidate_growth_bytes"])
    print("Size fields to update:",changed_sizes)
    print("End fields to update:",changed_ends)
    for e in errors: print("ERROR:",e)
    print("Report:",OUT)
    print("Read-only; no Forge changes.")
    return 0 if result["status"].endswith("PASSED") else 2

if __name__=="__main__": raise SystemExit(main())
