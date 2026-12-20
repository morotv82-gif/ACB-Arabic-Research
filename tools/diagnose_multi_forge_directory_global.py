#!/usr/bin/env python3
"""Read-only full-archive diagnostic for multi Forge LocalizationPackage directory records."""
from pathlib import Path
import mmap, struct, hashlib

GAME=(Path.home()/"storage"/"shared"/"Download"/"1DMP"/"General"/"Assassins-Creed-Brotherhood-apkvision"/"Assassins Creed Brotherhood")
FORGE=GAME/"multi"/"DataPC.forge"
HEADER=444
ID_OFFSET=391
RECORD=16
OVERHEAD=440
NAMES=("LocalizationPackage_English_Subtitles","LocalizationPackage_French_Subtitles")

def sha(path):
 h=hashlib.sha256()
 with path.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
 return h.hexdigest()

def all_hits(mm,needle):
 out=[]; p=0
 while True:
  p=mm.find(needle,p)
  if p<0: return out
  out.append(p); p+=1

def main():
 if not FORGE.is_file(): raise SystemExit("ERROR: missing "+str(FORGE))
 print("ARCHIVE_BYTES:",FORGE.stat().st_size)
 print("ARCHIVE_SHA256:",sha(FORGE))
 with FORGE.open("rb") as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as mm:
  resources=[]
  p=0
  while True:
   p=mm.find(b"FILEDATA",p)
   if p<0: break
   if p+HEADER<=len(mm):
    h=mm[p:p+HEADER]; nul=h.find(b"\0",8)
    if nul>8:
     name=h[8:nul].decode("ascii","replace")
     if name in NAMES:
      resources.append((name,p,h[ID_OFFSET:ID_OFFSET+4]))
   p+=1
  print("TARGET_HEADERS:",len(resources))
  for name,start,rid in resources:
   print("\nRESOURCE:",name,"START:",start,"ID:",rid.hex())
   hits=all_hits(mm,rid)
   print("ID_OCCURRENCES_ENTIRE_ARCHIVE:",len(hits))
   valid=[]
   for q in hits:
    if q+RECORD>len(mm): continue
    size,end,reserved=struct.unpack_from("<III",mm,q+4)
    if end>=size+OVERHEAD and end-(size+OVERHEAD)==start:
     valid.append((q,size,end,reserved))
   print("EXACT_ARITHMETIC_MATCHES:",len(valid))
   for q,size,end,reserved in valid[:30]:
    print("MATCH offset=",q,"size=",size,"end=",end,"reserved=",reserved)
   for q in hits:
    if q+RECORD<=len(mm):
     size,end,reserved=struct.unpack_from("<III",mm,q+4)
     derived=end-(size+OVERHEAD)
     print("OCCURRENCE",q,"RAW16",mm[q:q+16].hex(),"SIZE",size,"END",end,"RESERVED",reserved,"DERIVED_START",derived,"DELTA_FROM_HEADER",derived-start)
   # Inspect the first directory-like occurrence even when the old root formula fails.
   if hits and hits[0]+RECORD<=len(mm):
    q=hits[0]
    size,end,reserved=struct.unpack_from("<III",mm,q+4)
    expected_end=start+size+OVERHEAD
    payload_start=start+HEADER
    payload_len=max(0,size-4)
    payload=mm[payload_start:min(payload_start+payload_len,len(mm))]
    print("CANDIDATE_RECORD_OFFSET:",q)
    print("RECORDED_SIZE:",size,"RECORDED_END:",end,"RESERVED:",reserved)
    print("EXPECTED_PACKAGE_END_ROOT_FORMULA:",expected_end)
    print("GAP_TO_RECORDED_END:",end-expected_end)
    print("HEADER_TO_PAYLOAD_BYTES:",HEADER,"CANDIDATE_PAYLOAD_BYTES:",len(payload))
    print("CANDIDATE_PAYLOAD_SHA256:",hashlib.sha256(payload).hexdigest())
    marker=bytes.fromhex("b58983d2")
    marker_hits=all_hits(mm[payload_start:min(payload_start+4096,len(mm))],marker)
    print("INDEX_MARKER_RELATIVE_OFFSETS:",marker_hits)
    for mi in marker_hits:
     absolute=payload_start+mi
     if absolute+8<=len(mm):
      declared=struct.unpack_from("<I",mm,absolute+4)[0]
      data_start=absolute+8
      data_end=data_start+declared
      print("INDEX_MARKER_DETAIL:","relative",mi,"absolute",absolute,
            "declared_length",declared,"declared_end",data_end,
            "gap_to_recorded_end",end-data_end,
            "tail_after_declared_hex",mm[data_end:min(data_end+32,len(mm))].hex()
            if data_end<=len(mm) else "OUT_OF_RANGE")
    print("HEADER_444_SHA256:",hashlib.sha256(mm[start:start+HEADER]).hexdigest())
    print("HEADER_FIRST_64:",mm[start:start+64].hex())
    print("EXPECTED_END_BYTES_32:",mm[expected_end:expected_end+32].hex() if expected_end<=len(mm) else "OUT_OF_RANGE")
    print("RECORDED_END_BYTES_32:",mm[end:end+32].hex() if end<=len(mm) else "OUT_OF_RANGE")
   print("FIRST_ID_OCCURRENCES:",hits[:20])
 print("\nREAD_ONLY: no archive bytes changed.")
if __name__=="__main__": main()
