#!/usr/bin/env python3
"""Read-only verification that known resource headers survived the Forge splice at projected offsets."""
from pathlib import Path
import json, hashlib

ROOT=Path.home()/"ACB_AR_WORK"
GAME=(Path.home()/"storage"/"shared"/"Download"/"1DMP"/"General"/
      "Assassins-Creed-Brotherhood-apkvision"/"Assassins Creed Brotherhood")
FORGE=GAME/"DataPC_ARABIC_TEST.forge"
CORR=ROOT/"extracted"/"french_forge_global_directory_correlation.json"
PREF=ROOT/"extracted"/"arabic_forge_replacement_impact_preflight.json"
BUILD=ROOT/"extracted"/"arabic_forge_experimental_build.json"
OUT=ROOT/"extracted"/"arabic_projected_resource_header_audit.json"
ID_OFFSET=391

def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
 return h.hexdigest()

def main():
 for p in (FORGE,CORR,PREF,BUILD):
  if not p.is_file(): raise RuntimeError("Missing input: "+str(p))
 corr=json.loads(CORR.read_text()); pref=json.loads(PREF.read_text()); build=json.loads(BUILD.read_text())
 digest=sha(FORGE)
 if digest!=build.get("output_sha256"): raise RuntimeError("Experimental Forge SHA differs from build report")
 if pref.get("status")!="ARABIC_FORGE_REPLACEMENT_IMPACT_PREFLIGHT_COMPLETE": raise RuntimeError("Preflight status invalid")
 projected={x["name"]:x for x in pref["projected_resources"]}
 headers=corr.get("resource_headers",[])
 if not headers: raise RuntimeError("No known resource headers in correlation report")
 rows=[]; errors=[]
 with FORGE.open("rb") as f:
  for h in headers:
   name=h["name"]; old_start=h["start"]; ident=h["id_hex"]
   if name in projected:
    p=projected[name]
    expected=old_start+(p["projected_start"]-p["original_start"])
   else:
    # Unlinked headers are separately projected by the preflight.
    matches=[x for x in pref.get("unlinked_resource_headers",[]) if x["name"]==name and x["start"]==old_start]
    if len(matches)!=1:
     errors.append(name+": no unique unlinked-header projection"); continue
    expected=matches[0]["projected_start"]
   try: raw_id=bytes.fromhex(ident)
   except ValueError:
    errors.append(name+": malformed header ID"); continue
   f.seek(expected+ID_OFFSET); got=f.read(len(raw_id))
   ok=(got==raw_id)
   if not ok: errors.append(name+": header ID mismatch at projected offset "+str(expected))
   rows.append({"name":name,"original_start":old_start,"projected_start":expected,
                "id_hex":ident,"observed_id_hex":got.hex(),"verified":ok,
                "directory_linked":name in projected})
 result={
  "status":"ARABIC_PROJECTED_RESOURCE_HEADER_AUDIT_PASSED" if rows and not errors and len(rows)==len(headers) else "ARABIC_PROJECTED_RESOURCE_HEADER_AUDIT_FAILED",
  "read_only":True,"forge_sha256":digest,"headers_expected":len(headers),
  "headers_verified":sum(x["verified"] for x in rows),"linked_headers":sum(x["directory_linked"] for x in rows),
  "unlinked_headers":sum(not x["directory_linked"] for x in rows),
  "headers":rows,"errors":errors,
  "limits":["Checks only known resource header IDs at projected positions.",
            "Does not validate unknown pointers, hashes, checksums, signatures, or runtime acceptance."]
 }
 OUT.parent.mkdir(parents=True,exist_ok=True); OUT.write_text(json.dumps(result,indent=2)+"\n")
 print("STATUS:",result["status"])
 print("Headers verified:",result["headers_verified"],"/",result["headers_expected"])
 print("Directory-linked:",result["linked_headers"],"| unlinked:",result["unlinked_headers"])
 for e in errors: print("ERROR:",e)
 print("Report:",OUT)
 print("Read-only; no Forge changes.")
 return 0 if result["status"].endswith("PASSED") else 2

if __name__=="__main__":
 try: raise SystemExit(main())
 except Exception as e: raise SystemExit("AUDIT FAILED: "+str(e))
