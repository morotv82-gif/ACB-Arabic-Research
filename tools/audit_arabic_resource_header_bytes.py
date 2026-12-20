#!/usr/bin/env python3
"""Read-only byte-exact comparison of all known 444-byte resource headers after the Arabic Forge splice."""
from pathlib import Path
import json, hashlib

ROOT=Path.home()/"ACB_AR_WORK"
GAME=(Path.home()/"storage"/"shared"/"Download"/"1DMP"/"General"/
      "Assassins-Creed-Brotherhood-apkvision"/"Assassins Creed Brotherhood")
ORIGINAL=GAME/"DataPC.forge"
EXPERIMENTAL=GAME/"DataPC_ARABIC_TEST.forge"
CORR=ROOT/"extracted"/"french_forge_global_directory_correlation.json"
PREF=ROOT/"extracted"/"arabic_forge_replacement_impact_preflight.json"
BUILD=ROOT/"extracted"/"arabic_forge_experimental_build.json"
OUT=ROOT/"extracted"/"arabic_resource_header_byte_audit.json"
HEADER_BYTES=444

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            h.update(block)
    return h.hexdigest()

def main():
    for p in (ORIGINAL,EXPERIMENTAL,CORR,PREF,BUILD):
        if not p.is_file():
            raise RuntimeError("Missing input: "+str(p))
    corr=json.loads(CORR.read_text())
    pref=json.loads(PREF.read_text())
    build=json.loads(BUILD.read_text())
    old_sha=sha(ORIGINAL)
    new_sha=sha(EXPERIMENTAL)
    if old_sha!=corr.get("forge_sha256"):
        raise RuntimeError("Original Forge SHA differs from correlation report")
    if new_sha!=build.get("output_sha256"):
        raise RuntimeError("Experimental Forge SHA differs from build report")
    if pref.get("status")!="ARABIC_FORGE_REPLACEMENT_IMPACT_PREFLIGHT_COMPLETE":
        raise RuntimeError("Arabic preflight status invalid")
    projected={x["name"]:x for x in pref.get("projected_resources",[])}
    headers=corr.get("resource_headers",[])
    if not headers:
        raise RuntimeError("No known resource headers")
    unlinked=pref.get("unlinked_resource_headers",[])
    rows=[]
    errors=[]
    seen=set()
    with ORIGINAL.open("rb") as old, EXPERIMENTAL.open("rb") as new:
        for h in headers:
            name=h["name"]
            old_start=h["start"]
            if name in projected:
                p=projected[name]
                new_start=old_start+(p["projected_start"]-p["original_start"])
                linked=True
            else:
                matches=[x for x in unlinked if x["name"]==name and x["start"]==old_start]
                if len(matches)!=1:
                    errors.append(name+": no unique projected location")
                    continue
                new_start=matches[0]["projected_start"]
                linked=False
            if old_start in seen:
                errors.append(name+": duplicate original header start")
                continue
            seen.add(old_start)
            if old_start<0 or old_start+HEADER_BYTES>ORIGINAL.stat().st_size:
                errors.append(name+": original header outside Forge bounds")
                continue
            if new_start<0 or new_start+HEADER_BYTES>EXPERIMENTAL.stat().st_size:
                errors.append(name+": projected header outside Forge bounds")
                continue
            old.seek(old_start); old_bytes=old.read(HEADER_BYTES)
            new.seek(new_start); new_bytes=new.read(HEADER_BYTES)
            exact=(len(old_bytes)==HEADER_BYTES and new_bytes==old_bytes)
            if not exact:
                errors.append(name+": 444-byte header differs at projected location")
            rows.append({
                "name":name,"original_start":old_start,"projected_start":new_start,
                "directory_linked":linked,"header_bytes_compared":HEADER_BYTES,
                "exact_match":exact,
                "first_difference":next((i for i,(a,b) in enumerate(zip(old_bytes,new_bytes)) if a!=b),None)
            })
    passed=bool(rows) and len(rows)==len(headers) and not errors and all(x["exact_match"] for x in rows)
    result={
        "status":"ARABIC_RESOURCE_HEADER_BYTE_AUDIT_PASSED" if passed else "ARABIC_RESOURCE_HEADER_BYTE_AUDIT_FAILED",
        "read_only":True,"original_forge_sha256":old_sha,
        "experimental_forge_sha256":new_sha,"header_bytes_each":HEADER_BYTES,
        "headers_expected":len(headers),"headers_compared":len(rows),
        "headers_exact":sum(x["exact_match"] for x in rows),
        "directory_linked":sum(x["directory_linked"] for x in rows),
        "unlinked":sum(not x["directory_linked"] for x in rows),
        "headers":rows,"errors":errors,
        "limits":[
            "Verifies exact preservation of the known 444-byte header blocks at projected locations.",
            "Does not prove that opaque fields inside headers contain no absolute pointers.",
            "Does not discover unknown headers or validate checksums, hashes, signatures, or runtime acceptance."
        ]
    }
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(result,indent=2)+"\n")
    print("STATUS:",result["status"])
    print("Headers byte-exact:",result["headers_exact"],"/",result["headers_expected"])
    print("Compared:",result["headers_compared"],"| linked:",result["directory_linked"],"| unlinked:",result["unlinked"])
    for e in errors: print("ERROR:",e)
    print("Report:",OUT)
    print("Read-only; no Forge changes.")
    return 0 if passed else 2

if __name__=="__main__":
    try: raise SystemExit(main())
    except Exception as e: raise SystemExit("AUDIT FAILED: "+str(e))
