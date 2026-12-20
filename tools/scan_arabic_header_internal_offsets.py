#!/usr/bin/env python3
"""Read-only scan of known Forge resource offsets embedded inside preserved 444-byte headers."""
from pathlib import Path
import json, hashlib, struct

ROOT=Path.home()/"ACB_AR_WORK"
GAME=(Path.home()/"storage"/"shared"/"Download"/"1DMP"/"General"/
      "Assassins-Creed-Brotherhood-apkvision"/"Assassins Creed Brotherhood")
ORIGINAL=GAME/"DataPC.forge"
EXPERIMENTAL=GAME/"DataPC_ARABIC_TEST.forge"
CORR=ROOT/"extracted"/"french_forge_global_directory_correlation.json"
PREF=ROOT/"extracted"/"arabic_forge_replacement_impact_preflight.json"
BUILD=ROOT/"extracted"/"arabic_forge_experimental_build.json"
HEADER_AUDIT=ROOT/"extracted"/"arabic_resource_header_byte_audit.json"
OUT=ROOT/"extracted"/"arabic_header_internal_offset_scan.json"
HEADER_BYTES=444

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()

def occurrences(buf, needle):
    out=[]; pos=0
    while True:
        pos=buf.find(needle,pos)
        if pos<0: return out
        out.append(pos); pos+=1

def main():
    for p in (ORIGINAL,EXPERIMENTAL,CORR,PREF,BUILD,HEADER_AUDIT):
        if not p.is_file(): raise RuntimeError("Missing input: "+str(p))
    corr=json.loads(CORR.read_text()); pref=json.loads(PREF.read_text())
    build=json.loads(BUILD.read_text()); ha=json.loads(HEADER_AUDIT.read_text())
    old_sha=sha(ORIGINAL); new_sha=sha(EXPERIMENTAL)
    if old_sha!=corr.get("forge_sha256"): raise RuntimeError("Original Forge SHA mismatch")
    if new_sha!=build.get("output_sha256"): raise RuntimeError("Experimental Forge SHA mismatch")
    if ha.get("status")!="ARABIC_RESOURCE_HEADER_BYTE_AUDIT_PASSED": raise RuntimeError("Header byte audit is not passing")
    if ha.get("original_forge_sha256")!=old_sha or ha.get("experimental_forge_sha256")!=new_sha:
        raise RuntimeError("Header audit SHA mismatch")
    resources=pref.get("projected_resources",[])
    if not resources: raise RuntimeError("No projected resources")
    target=pref["target"]
    target_row=next((x for x in resources if x["name"]==target),None)
    if target_row is None: raise RuntimeError("Replacement target missing")
    growth=pref["candidate_growth_bytes"]
    values={}
    for r in resources:
        for field in ("original_start","original_end"):
            v=r[field]
            values.setdefault(v,[]).append({"resource":r["name"],"field":field})
    headers=corr.get("resource_headers",[])
    if len(headers)!=ha.get("headers_expected"): raise RuntimeError("Header inventory count mismatch")
    projected={x["name"]:x for x in resources}
    unlinked=pref.get("unlinked_resource_headers",[])
    rows=[]; total=0
    with ORIGINAL.open("rb") as old, EXPERIMENTAL.open("rb") as new:
        for h in headers:
            name=h["name"]; old_start=h["start"]
            if name in projected:
                p=projected[name]
                new_start=old_start+(p["projected_start"]-p["original_start"])
            else:
                m=[x for x in unlinked if x["name"]==name and x["start"]==old_start]
                if len(m)!=1: raise RuntimeError("No unique projected location for "+name)
                new_start=m[0]["projected_start"]
            old.seek(old_start); ob=old.read(HEADER_BYTES)
            new.seek(new_start); nb=new.read(HEADER_BYTES)
            if len(ob)!=HEADER_BYTES or nb!=ob: raise RuntimeError("Header changed since byte audit: "+name)
            matches=[]
            for value,labels in values.items():
                for endian,needle in (("little",struct.pack("<I",value)),("big",struct.pack(">I",value))):
                    for pos in occurrences(ob,needle):
                        refs=[]
                        for label in labels:
                            refs.append(label)
                        shifted=any(x["resource"]!=target and x["resource"] in projected and
                                    projected[x["resource"]]["original_start"]>=target_row["original_start"]
                                    for x in labels)
                        matches.append({"header_offset":pos,"value":value,"endian":endian,
                                        "possible_targets":refs,
                                        "points_to_shifted_resource_region":shifted})
            total+=len(matches)
            rows.append({"header":name,"original_start":old_start,"projected_start":new_start,
                         "known_offset_pattern_hits":len(matches),"matches":matches})
    suspicious=[{"header":x["header"],**m} for x in rows for m in x["matches"] if m["points_to_shifted_resource_region"]]
    result={
      "status":"ARABIC_HEADER_INTERNAL_OFFSET_SCAN_COMPLETE",
      "read_only":True,"original_forge_sha256":old_sha,"experimental_forge_sha256":new_sha,
      "headers_scanned":len(rows),"header_bytes_each":HEADER_BYTES,
      "known_resource_offset_values":len(values),"total_pattern_hits":total,
      "headers_with_hits":sum(x["known_offset_pattern_hits"]>0 for x in rows),
      "possible_stale_internal_references":len(suspicious),
      "possible_stale_references":suspicious,"headers":rows,
      "limits":[
        "Scans only known original resource start/end values as 32-bit little- and big-endian patterns.",
        "A byte-pattern match may be incidental and is not proof of a pointer.",
        "Does not discover other pointer widths, encodings, hashes, checksums, or unknown indexes.",
        "No Forge bytes are modified; runtime acceptance remains untested."
      ]
    }
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(result,indent=2)+"\n")
    print("STATUS:",result["status"])
    print("Headers scanned:",len(rows),"/",len(headers))
    print("Known offset pattern hits:",total,"| headers with hits:",result["headers_with_hits"])
    print("Possible references into shifted regions:",len(suspicious))
    for x in suspicious[:30]:
        print("POSSIBLE_STALE:",x["header"],"| header offset:",x["header_offset"],
              "| value:",x["value"],"| endian:",x["endian"],"| targets:",x["possible_targets"])
    print("Report:",OUT)
    print("Read-only; no Forge changes.")
    return 0

if __name__=="__main__":
    try: raise SystemExit(main())
    except Exception as e: raise SystemExit("AUDIT FAILED: "+str(e))
