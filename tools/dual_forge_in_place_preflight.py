#!/usr/bin/env python3
"""Read-only preflight for in-place French subtitle replacement in both ACB Forge archives."""
from pathlib import Path
import mmap, hashlib, json, struct, sys

ROOT=Path.home()/"ACB_AR_WORK"
GAME=(Path.home()/"storage"/"shared"/"Download"/"1DMP"/"General"/"Assassins-Creed-Brotherhood-apkvision"/"Assassins Creed Brotherhood")
FILES=[("root",GAME/"DataPC.forge"),("multi",GAME/"multi"/"DataPC.forge")]
CANDIDATE=ROOT/"roundtrip_tests"/"Arabic_Translation_Compressed_Candidate.bin"
ALT=ROOT/"roundtrip_tests"/"Arabic_Translation_Five_Table_Candidate.bin"
TARGETS=("LocalizationPackage_French_Subtitles","LocalizationPackage_English_Subtitles")
HEADER=444
ID_OFF=391
LIMIT=2*1024*1024
OVERHEAD=440
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
 return h.hexdigest()
def scan(path,label):
 if not path.is_file(): raise RuntimeError(f"{label}: missing archive: {path}")
 found=[]
 with path.open("rb") as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as mm:
  pos=0
  while True:
   pos=mm.find(b"FILEDATA",pos)
   if pos<0: break
   if pos+HEADER<=len(mm):
    h=mm[pos:pos+HEADER]
    tail=h[8:]
    nul=tail.find(b"\0")
    if nul>0:
     name=tail[:nul].decode("ascii","replace")
     if name in TARGETS:
      rid=h[ID_OFF:ID_OFF+4]
      entries=[]
      q=0
      while True:
       q=mm.find(rid,q,min(LIMIT,len(mm)))
       if q<0: break
       if q+16<=min(LIMIT,len(mm)):
        size,end=struct.unpack_from("<II",mm,q+4)
        if end-(size+OVERHEAD)==pos:
         entries.append({"entry_offset":q,"size":size,"end":end,"derived_start":end-(size+OVERHEAD)})
       q+=1
      found.append({"name":name,"resource_start":pos,"resource_id":rid.hex(),"directory_matches":entries})
   pos+=1
 by={n:[x for x in found if x["name"]==n] for n in TARGETS}
 if any(len(by[n])!=1 for n in TARGETS):
  status="NEEDS_MANUAL_MAPPING"
 else:
  status="RESOURCE_HEADERS_AND_DIRECTORY_CORRELATION_FOUND"
 return {"archive":label,"path":str(path),"bytes":path.stat().st_size,"sha256":sha(path),
         "resource_headers":found,"by_target":{n:len(by[n]) for n in TARGETS},
         "status":status}
def main():
 cand= CANDIDATE if CANDIDATE.is_file() else ALT
 if not cand.is_file(): raise RuntimeError("Arabic candidate missing (Compressed or Five_Table)")
 reports=[scan(p,n) for n,p in FILES]
 result={"status":"DUAL_FORGE_READ_ONLY_PREFLIGHT_COMPLETE","candidate":str(cand),
         "candidate_bytes":cand.stat().st_size,"candidate_sha256":sha(cand),
         "archives":reports,"read_only":True,
         "write_performed":False,
         "note":"Directory correlation alone does not establish runtime acceptance or unknown index/checksum safety."}
 out=ROOT/"extracted"/"dual_forge_in_place_preflight.json"
 out.parent.mkdir(parents=True,exist_ok=True)
 out.write_text(json.dumps(result,indent=2)+"\n")
 print("STATUS:",result["status"])
 print("CANDIDATE:",cand,"| bytes:",cand.stat().st_size,"| sha256:",sha(cand))
 for a in reports:
  print("\\nARCHIVE:",a["archive"],"| bytes:",a["bytes"],"| sha256:",a["sha256"])
  print("STATUS:",a["status"])
  for x in a["resource_headers"]:
   print(x["name"],"| start:",x["resource_start"],"| ID:",x["resource_id"],"| directory:",x["directory_matches"])
 print("REPORT:",out)
 print("READ-ONLY: no archive bytes changed.")
if __name__=="__main__":
 try: main()
 except Exception as e: sys.exit("PREFLIGHT FAILED: "+str(e))
