#!/usr/bin/env python3
"""Read-only preflight for replacing all French subtitle strings with Arabic.

Checks exact key coverage, non-empty translations, one-character fragment
availability, projected token byte lengths, and UInt16 EndOffset limits.
Never writes or modifies a package.
"""
from __future__ import annotations
import csv, hashlib, json, struct
from collections import Counter
from pathlib import Path
from french_decode_validation import MARKER, decode_fragments

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
FRENCH_CSV = ROOT / "extracted" / "LocalizationPackage_French_Subtitles.csv"
ARABIC_CSV = ROOT / "github" / "Arabic_Translation_Full.csv"
CAPACITY = ROOT / "extracted" / "arabic_fragment_capacity_audit.json"
EXPECTED_SHA = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"

def need(ok, msg):
    if not ok: raise SystemExit("PREFLIGHT BLOCKED: " + msg)

def read_rows(path, text_field):
    out={}
    with path.open("r",encoding="utf-8-sig",newline="") as f:
        rd=csv.DictReader(f)
        need({"table","string_id",text_field}.issubset(rd.fieldnames or []),f"CSV schema mismatch: {path.name}")
        for line,r in enumerate(rd,2):
            k=(int(r["table"]),int(r["string_id"]))
            need(k not in out,f"duplicate key {k} in {path.name} line {line}")
            out[k]=(r.get(text_field) or "")
    return out

def token_size(ref, max_index):
    code=ref-1
    if code < max_index: return 1
    wide=code+max_index*255
    if wide <= 0xFEFF: return 2
    if code <= 0x7FFF: return 3
    raise ValueError(f"fragment index cannot be tokenized: {ref}")

def main():
    for p in (SOURCE,FRENCH_CSV,ARABIC_CSV,CAPACITY): need(p.is_file(),f"missing {p}")
    raw=SOURCE.read_bytes()
    need(len(raw)==140554 and hashlib.sha256(raw).hexdigest()==EXPECTED_SHA,"immutable French source SHA/size mismatch")
    fr=read_rows(FRENCH_CSV,"text")
    ar=read_rows(ARABIC_CSV,"arabic_text")
    need(set(fr)==set(ar),f"French/Arabic key mismatch: French={len(fr)} Arabic={len(ar)}")
    empty=[k for k,v in ar.items() if not v.strip()]
    need(not empty,f"{len(empty)} Arabic translations are empty; sample={empty[:10]}")
    marker=raw.find(MARKER)
    need(marker>=0 and raw.find(MARKER,marker+1)<0,"indexed marker missing/ambiguous")
    data=raw[marker+8:]
    max_index,frag_count=struct.unpack_from(">HH",data,0)
    fragments=decode_fragments(data,frag_count)
    char_to_ref={}
    for i,s in enumerate(fragments):
        if len(s)==1: char_to_ref.setdefault(s,i)
    cap=json.loads(CAPACITY.read_text(encoding="utf-8"))
    need(cap.get("all_capacity_checks_pass") is True,"Arabic fragment capacity audit failed")
    plan=cap.get("hypothetical_append_plan",[])
    for n,item in enumerate(plan):
        ref=int(item["fragment_index"])
        need(ref==frag_count+n,f"non-contiguous append plan at {n}")
        ch=chr(int(item["codepoint"]))
        need(ch not in char_to_ref,f"append plan duplicates existing leaf {ord(ch):04X}")
        char_to_ref[ch]=ref
    need(len(plan)==89,f"expected 89 append records, found {len(plan)}")
    table_count_pos=4+frag_count*4
    table_count=struct.unpack_from(">H",data,table_count_pos)[0]
    need(table_count==4,f"expected 4 source tables, found {table_count}")
    desc=table_count_pos+2
    summaries=[]
    missing=Counter()
    total_bytes=0
    for ti in range(table_count):
        first_id,text_off,entries_off=struct.unpack_from(">III",data,desc+ti*12)
        count,first_end=struct.unpack_from(">HH",data,entries_off)
        ids=[first_id]; ends=[first_end]
        pos=entries_off+4
        for _ in range(count):
            delta,end=struct.unpack_from(">HH",data,pos); pos+=4
            ids.append(first_id+delta); ends.append(end)
        need(all((ti,sid) in ar for sid in ids),f"Arabic CSV missing IDs in table {ti}")
        encoded=0
        max_row=0
        for sid in ids:
            text=ar[(ti,sid)]
            row_bytes=0
            for ch in text:
                ref=char_to_ref.get(ch)
                if ref is None:
                    missing[ch]+=1
                else:
                    row_bytes+=token_size(ref,max_index)
            encoded+=row_bytes
            max_row=max(max_row,row_bytes)
        total_bytes+=encoded
        summaries.append({"table":ti,"rows":len(ids),"projected_encoded_bytes":encoded,
                          "fits_uint16_endoffset":encoded<=65535,"max_single_row_bytes":max_row,
                          "source_final_endoffset":ends[-1]})
    need(not missing, "characters absent from existing+planned leaf fragments: "+", ".join(f"U+{ord(c):04X}({n})" for c,n in missing.most_common(30)))
    report={"status":"ARABIC_FULL_TRANSLATION_PREFLIGHT_COMPLETE","source_sha256":EXPECTED_SHA,
            "french_rows":len(fr),"arabic_rows":len(ar),"empty_translations":0,
            "new_leaf_fragments":len(plan),"tables":summaries,
            "all_tables_fit_uint16":all(x["fits_uint16_endoffset"] for x in summaries),
            "total_projected_encoded_bytes":total_bytes,
            "limitations":["Read-only preflight; no package is written.",
             "Uses one-character fragment references, not a compression optimizer.",
             "Does not prove RTL, shaping, font selection, Forge replacement, or in-game acceptance."]}
    out=ROOT/"extracted"/"arabic_full_translation_preflight.json"
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("STATUS:",report["status"])
    print("French/Arabic rows:",len(fr),"/",len(ar))
    print("New leaf fragments:",len(plan))
    for t in summaries: print(f"TABLE {t['table']}: rows={t['rows']} bytes={t['projected_encoded_bytes']} UInt16_fit={t['fits_uint16_endoffset']}")
    print("Missing characters:",len(missing))
    print("Total projected bytes:",total_bytes)
    print("ALL_TABLES_FIT_UINT16:",report["all_tables_fit_uint16"])
    print("Report:",out)
    return 0
if __name__=="__main__": main()
