#!/usr/bin/env python3
"""Independent read-only byte-for-byte audit of the experimental Forge copy."""
from pathlib import Path
import json, hashlib, struct

ROOT=Path.home()/"ACB_AR_WORK"
GAME=(Path.home()/"storage"/"shared"/"Download"/"1DMP"/"General"/
      "Assassins-Creed-Brotherhood-apkvision"/"Assassins Creed Brotherhood")
SRC=GAME/"DataPC.forge"
OUTFILE=GAME/"DataPC_ARABIC_TEST.forge"
CAND=ROOT/"roundtrip_tests"/"Arabic_Translation_Compressed_Candidate.bin"
PLAN=ROOT/"extracted"/"arabic_directory_patch_plan_audit.json"
PREF=ROOT/"extracted"/"arabic_forge_replacement_impact_preflight.json"
BUILD=ROOT/"extracted"/"arabic_forge_experimental_build.json"
REPORT=ROOT/"extracted"/"arabic_experimental_forge_independent_audit.json"
TARGET="LocalizationPackage_French_Subtitles"
HEADER=444
CHUNK=4*1024*1024

def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
 return h.hexdigest()

def require(ok,msg):
 if not ok: raise RuntimeError(msg)

def compare_stream(a, b, n, label):
 pos=0
 while pos<n:
  want=min(CHUNK,n-pos)
  x=a.read(want); y=b.read(want)
  require(len(x)==want and len(y)==want,label+': unexpected EOF')
  require(x==y,label+': byte mismatch at relative offset '+str(pos))
  pos+=want
 return pos
def compare_stream_masked(a, b, n, masked_ranges, label):
 pos=0
 ranges=sorted(masked_ranges)
 while pos<n:
  want=min(CHUNK,n-pos)
  x=bytearray(a.read(want)); y=bytearray(b.read(want))
  require(len(x)==want and len(y)==want,label+': unexpected EOF')
  lo,hi=pos,pos+want
  for rs,re in ranges:
   if re<=lo: continue
   if rs>=hi: break
   s=max(rs,lo)-lo; e=min(re,hi)-lo
   x[s:e]=bytes(e-s); y[s:e]=bytes(e-s)
  require(x==y,label+': unexpected byte mismatch at relative offset '+str(pos))
  pos+=want
 return pos

def main():
 for p in (SRC,OUTFILE,CAND,PLAN,PREF,BUILD):
  require(p.is_file(),"Missing input: "+str(p))
 plan=json.loads(PLAN.read_text()); pref=json.loads(PREF.read_text()); build=json.loads(BUILD.read_text())
 require(plan.get("status")=="ARABIC_DIRECTORY_PATCH_PLAN_AUDIT_PASSED","Directory plan not passed")
 require(build.get("status")=="ARABIC_EXPERIMENTAL_FORGE_COPY_BUILT","Build report not successful")
 require(build.get("output_sha256")==sha(OUTFILE),"Output SHA does not match build report")
 src_sha=sha(SRC); cand_sha=sha(CAND); out_sha=sha(OUTFILE)
 require(src_sha==build.get("original_sha256_before")==build.get("original_sha256_after"),"Original Forge SHA mismatch")
 require(cand_sha==build.get("candidate_sha256")==plan.get("candidate_sha256"),"Candidate SHA mismatch")
 resources={x["name"]:x for x in pref["projected_resources"]}
 target=resources[TARGET]; start=target["original_start"]; end=target["original_end"]
 candidate_size=CAND.stat().st_size
 growth=candidate_size-(end-start-HEADER)
 require(growth==pref["candidate_growth_bytes"]==plan["candidate_growth_bytes"],"Growth mismatch")
 require(OUTFILE.stat().st_size==SRC.stat().st_size+growth,"Output file length mismatch")
 # Verify the exact splice: prefix, original 444-byte header, candidate payload, untouched suffix.
 with SRC.open("rb") as s, OUTFILE.open("rb") as o, CAND.open("rb") as c:
  masked=[(r["entry_offset"]+4,r["entry_offset"]+12) for r in plan["patch_plan"]]
  require(compare_stream_masked(s,o,start,masked,"Prefix outside directory patch fields") == start,"Prefix comparison incomplete")
  old_header=s.read(HEADER); new_header=o.read(HEADER)
  require(len(old_header)==HEADER and old_header==new_header,"Original 444-byte resource header was not preserved exactly")
  require(compare_stream(c,o,candidate_size,"Arabic candidate payload") == candidate_size,"Candidate comparison incomplete")
  s.seek(end)
  suffix_len=SRC.stat().st_size-end
  require(compare_stream(s,o,suffix_len,"Suffix") == suffix_len,"Suffix comparison incomplete")
  require(o.read(1)==b"","Unexpected trailing output bytes")
 # Every directory record is verified against source identity and planned new values.
 rows=plan["patch_plan"]
 require(len(rows)==56,"Expected 56 patch rows")
 changed_size=changed_end=0
 with SRC.open("rb") as s, OUTFILE.open("rb") as o:
  seen=set()
  for r in rows:
   off=r["entry_offset"]
   require(off+16<=start,"Directory record is not wholly in unchanged prefix")
   require(off not in seen,"Duplicate directory entry offset")
   seen.add(off)
   s.seek(off); old=s.read(16)
   o.seek(off); new=o.read(16)
   require(len(old)==16 and len(new)==16,"Truncated directory record")
   require(old[:4]==new[:4],"Resource ID bytes changed: "+r["resource"])
   old_size,old_end,old_reserved=struct.unpack("<III",old[4:16])
   new_size,new_end,new_reserved=struct.unpack("<III",new[4:16])
   require(old_size==r["old_size"] and old_end==r["old_end"],"Original directory baseline mismatch: "+r["resource"])
   require(new_size==r["new_size"] and new_end==r["new_end"],"Patched directory fields mismatch: "+r["resource"])
   require(old_reserved==new_reserved,"Reserved directory field changed: "+r["resource"])
   changed_size += (new_size!=old_size)
   changed_end += (new_end!=old_end)
 require(changed_size==1 and changed_end==55,"Unexpected number of changed directory fields")
 # Verify output splice coordinates for all projected directory resources.
 for name,p in resources.items():
  r=next(x for x in rows if x["resource"]==name)
  require(r["new_end"]-(r["new_size"]+440)==p["projected_start"],"Projected start equation mismatch: "+name)
 result={
  "status":"ARABIC_EXPERIMENTAL_FORGE_INDEPENDENT_AUDIT_PASSED",
  "read_only":True,"runtime_tested":False,
  "original_sha256":src_sha,"candidate_sha256":cand_sha,"output_sha256":out_sha,
  "original_bytes":SRC.stat().st_size,"candidate_bytes":candidate_size,"output_bytes":OUTFILE.stat().st_size,
  "growth_bytes":growth,"prefix_bytes_exact":start,"header_bytes_exact":HEADER,
  "candidate_payload_bytes_exact":candidate_size,"suffix_bytes_exact":SRC.stat().st_size-end,
  "directory_records_verified":len(rows),"size_fields_changed":changed_size,"end_fields_changed":changed_end,
  "reserved_fields_preserved":True,
  "limits":[
   "Confirms byte-exact splice and all 56 known directory records only.",
   "Does not prove unknown offset references, hashes, checksums, signatures, or secondary indexes are valid.",
   "Does not prove runtime acceptance or Arabic text rendering in the game."
  ]
 }
 REPORT.parent.mkdir(parents=True,exist_ok=True)
 REPORT.write_text(json.dumps(result,indent=2)+"\n")
 print("STATUS:",result["status"])
 print("Original SHA unchanged:",src_sha==build["original_sha256_before"])
 print("Prefix/header/candidate/suffix exact: YES")
 print("Directory records:",len(rows),"/ 56")
 print("Changed fields: size",changed_size,"| end",changed_end)
 print("Output SHA256:",out_sha)
 print("WARNING: runtime acceptance remains untested.")
 print("Report:",REPORT)
 return 0

if __name__=="__main__":
 try: raise SystemExit(main())
 except Exception as e: raise SystemExit("AUDIT FAILED: "+str(e))
