#!/usr/bin/env python3
"""Read-only planner for UInt16-safe Arabic subtitle table partitions.

Keeps every original String ID and row order. It estimates partitions using
the current one-character fragment tokenization; it does not write packages.
"""
from __future__ import annotations
import csv,json,struct,hashlib
from pathlib import Path
from french_decode_validation import MARKER,decode_fragments
ROOT=Path.home()/"ACB_AR_WORK"
BIN=ROOT/"source_corrected"/"LocalizationPackage_French_Subtitles.bin"
AR=ROOT/"github"/"Arabic_Translation_Full.csv"
CAP=ROOT/"extracted"/"arabic_fragment_capacity_audit.json"
OUT=ROOT/"extracted"/"arabic_table_split_preflight.json"
SHA="fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"
def need(x,m):
    if not x: raise SystemExit("SPLIT PREFLIGHT BLOCKED: "+m)
def read_ar():
    d={}
    with AR.open("r",encoding="utf-8-sig",newline="") as f:
        r=csv.DictReader(f)
        need({"table","string_id","arabic_text"}.issubset(r.fieldnames or []),"Arabic CSV schema mismatch")
        for n,row in enumerate(r,2):
            k=(int(row["table"]),int(row["string_id"]))
            need(k not in d,f"duplicate key {k} at line {n}")
            d[k]=row.get("arabic_text") or ""
    return d
def tokbytes(ref,m):
    c=ref-1
    if c<m:return 1
    w=c+m*255
    if w<=0xFEFF:return 2
    if c<=0x7FFF:return 3
    raise ValueError("fragment reference outside token range")
def main():
    for p in (BIN,AR,CAP):need(p.is_file(),f"missing {p}")
    raw=BIN.read_bytes()
    need(len(raw)==140554 and hashlib.sha256(raw).hexdigest()==SHA,"French baseline mismatch")
    cap=json.loads(CAP.read_text())
    need(cap.get("all_capacity_checks_pass") is True,"Arabic fragment capacity audit failed")
    rows=read_ar()
    marker=raw.find(MARKER);need(marker>=0 and raw.find(MARKER,marker+1)<0,"marker missing/ambiguous")
    data=raw[marker+8:];m,fc=struct.unpack_from(">HH",data,0)
    frags=decode_fragments(data,fc)
    ref={}
    for i,s in enumerate(frags):
        if len(s)==1:ref.setdefault(s,i)
    plan=cap["hypothetical_append_plan"]
    need(len(plan)==89,"expected 89 Arabic leaf additions")
    for x in plan:ref[chr(int(x["codepoint"]))]=int(x["fragment_index"])
    tcpos=4+fc*4;tc=struct.unpack_from(">H",data,tcpos)[0]
    need(tc==4,"source table count changed")
    ds=tcpos+2; plans=[]; total=0
    for ti in range(tc):
        first,to,eo=struct.unpack_from(">III",data,ds+ti*12)
        n,first_end=struct.unpack_from(">HH",data,eo)
        ids=[first];ends=[first_end];p=eo+4
        for _ in range(n):
            delta,end=struct.unpack_from(">HH",data,p);p+=4
            ids.append(first+delta);ends.append(end)
        need(all((ti,sid) in rows for sid in ids),f"missing Arabic rows in table {ti}")
        sized=[]
        for sid in ids:
            text=rows[(ti,sid)]
            need(bool(text.strip()),f"empty Arabic translation: table={ti}, id={sid}")
            try: size=sum(tokbytes(ref[c],m) for c in text)
            except KeyError as e: raise SystemExit(f"character not in audited repertoire: {e}")
            sized.append((sid,size))
        chunks=[];cur=[];used=0
        for sid,size in sized:
            need(size<=65535,f"single string exceeds UInt16: {ti}/{sid}/{size}")
            if cur and used+size>65535:
                chunks.append({"first_id":cur[0][0],"last_id":cur[-1][0],"rows":len(cur),"encoded_bytes":used})
                cur=[];used=0
            cur.append((sid,size));used+=size
        if cur:chunks.append({"first_id":cur[0][0],"last_id":cur[-1][0],"rows":len(cur),"encoded_bytes":used})
        for ch in chunks:need(ch["encoded_bytes"]<=65535,"planner emitted oversized subtable")
        plans.append({"source_table":ti,"source_rows":len(ids),"subtables":chunks,
                      "subtable_count":len(chunks),"largest_subtable_bytes":max(x["encoded_bytes"] for x in chunks)})
        total+=len(chunks)
    result={"status":"ARABIC_TABLE_SPLIT_PREFLIGHT_COMPLETE","original_table_count":tc,
            "planned_table_count":total,"tables":plans,"preserves_all_string_ids":True,
            "all_subtables_fit_uint16":all(x["largest_subtable_bytes"]<=65535 for x in plans),
            "limitations":["Read-only partition estimate; no package written.",
            "Uses one-character tokenization and may overestimate size.",
            "A larger table count is not yet proven accepted by the game.",
            "Package descriptor, text offsets, directories, and prefix lengths still require a dedicated writer and round-trip validator."]}
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print("STATUS:",result["status"])
    print("Original/planned table count:",tc,"/",total)
    for t in plans:
        print(f"SOURCE TABLE {t['source_table']}: rows={t['source_rows']} => {t['subtable_count']} subtables")
        for i,c in enumerate(t["subtables"]):
            print(f"  PART {i+1}: IDs {c['first_id']}-{c['last_id']} rows={c['rows']} bytes={c['encoded_bytes']}")
    print("PRESERVES_ALL_STRING_IDS:",result["preserves_all_string_ids"])
    print("ALL_SUBTABLES_FIT_UINT16:",result["all_subtables_fit_uint16"])
    print("Report:",OUT)
if __name__=="__main__":main()
