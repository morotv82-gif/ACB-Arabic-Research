#!/usr/bin/env python3
"""Read-only Re-Pair-style Arabic fragment compression feasibility test.

Builds hypothetical composite fragments from adjacent token pairs across all
Arabic strings, then reports exact projected byte counts per original table.
Does not write or modify any package, CSV, or fragment table.
"""
from __future__ import annotations
import csv, json, struct, hashlib
from collections import Counter
from pathlib import Path
from french_decode_validation import MARKER, decode_fragments

ROOT=Path.home()/"ACB_AR_WORK"
BIN=ROOT/"source_corrected"/"LocalizationPackage_French_Subtitles.bin"
AR=ROOT/"github"/"Arabic_Translation_Full.csv"
CAP=ROOT/"extracted"/"arabic_fragment_capacity_audit.json"
OUT=ROOT/"extracted"/"arabic_composite_compression_preflight.json"
SHA="fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"
LIMIT=0x7FFF

def need(x,m):
    if not x: raise SystemExit("COMPRESSION PREFLIGHT BLOCKED: "+m)

def token_size(ref,m):
    code=ref-1
    if code<0: raise ValueError("reserved fragment zero")
    if code<m:return 1
    if code+m*255<=0xFEFF:return 2
    if code<=0x7FFF:return 3
    raise ValueError(f"fragment ref {ref} cannot be encoded")

def main():
    for p in (BIN,AR,CAP): need(p.is_file(),f"missing {p}")
    raw=BIN.read_bytes()
    need(len(raw)==140554 and hashlib.sha256(raw).hexdigest()==SHA,"immutable baseline mismatch")
    cap=json.loads(CAP.read_text(encoding="utf-8"))
    need(cap.get("all_capacity_checks_pass") is True,"Arabic leaf capacity audit failed")
    marker=raw.find(MARKER); need(marker>=0 and raw.find(MARKER,marker+1)<0,"marker missing/ambiguous")
    data=raw[marker+8:]
    max_index,old_count=struct.unpack_from(">HH",data,0)
    fragments=decode_fragments(data,old_count)
    char_ref={}
    for i,s in enumerate(fragments):
        if len(s)==1: char_ref.setdefault(s,i)
    plan=cap["hypothetical_append_plan"]
    need(len(plan)==89,"expected 89 leaf fragments")
    records=[]
    for x in plan:
        idx=int(x["fragment_index"]); ch=chr(int(x["codepoint"]))
        need(idx==old_count+len(records),"non-contiguous leaf append plan")
        char_ref[ch]=idx
        records.append((ord(ch),0))
    ref_count=old_count+len(records)
    need(ref_count==3200,"unexpected initial fragment count")

    rows_by_table=[[] for _ in range(4)]
    with AR.open("r",encoding="utf-8-sig",newline="") as f:
        rd=csv.DictReader(f)
        need({"table","string_id","arabic_text"}.issubset(rd.fieldnames or []),"Arabic CSV schema mismatch")
        seen=set()
        for n,r in enumerate(rd,2):
            t,sid=int(r["table"]),int(r["string_id"]); txt=r.get("arabic_text") or ""
            need(0<=t<4 and (t,sid) not in seen,f"bad/duplicate row {n}")
            seen.add((t,sid)); need(txt.strip(),f"empty translation {t}/{sid}")
            try: seq=[char_ref[c] for c in txt]
            except KeyError as e: raise SystemExit(f"character absent from leaf repertoire: {e}")
            rows_by_table[t].append((sid,seq))
    need(sum(map(len,rows_by_table))==4925,"expected 4925 Arabic rows")
    # Verify row counts and source String IDs against original descriptors.
    tcpos=4+old_count*4
    need(struct.unpack_from(">H",data,tcpos)[0]==4,"source is not four tables")
    dpos=tcpos+2
    for ti in range(4):
        first,to,eo=struct.unpack_from(">III",data,dpos+ti*12)
        n,first_end=struct.unpack_from(">HH",data,eo)
        ids=[first]; p=eo+4
        for _ in range(n):
            delta,end=struct.unpack_from(">HH",data,p);p+=4;ids.append(first+delta)
        need([sid for sid,_ in rows_by_table[ti]]==ids,
             f"Arabic CSV ordering/IDs differ from source table {ti}")

    initial=[]
    for trows in rows_by_table:
        initial.append(sum(token_size(r,max_index) for _,seq in trows for r in seq))
    history=[]
    # Re-Pair: choose the globally most frequent pair with positive token-byte
    # saving. Replace non-overlapping occurrences in every string.
    while ref_count < LIMIT:
        counts=Counter()
        for trows in rows_by_table:
            for _,seq in trows:
                counts.update(zip(seq,seq[1:]))
        if not counts: break
        best=None; best_score=0
        for pair,freq in counts.items():
            new_cost=token_size(ref_count,max_index)
            saving=token_size(pair[0],max_index)+token_size(pair[1],max_index)-new_cost
            score=freq*saving
            if saving>0 and score>best_score:
                best,best_score=pair,score
        if best is None: break
        left,right=best
        new_ref=ref_count
        # Composite fragment record layout is (right, left).
        records.append((right,left))
        ref_count+=1
        replaced=0
        for trows in rows_by_table:
            for ri,(sid,seq) in enumerate(trows):
                out=[];i=0
                while i<len(seq):
                    if i+1<len(seq) and seq[i]==left and seq[i+1]==right:
                        out.append(new_ref);i+=2;replaced+=1
                    else:
                        out.append(seq[i]);i+=1
                trows[ri]=(sid,out)
        need(replaced>=2,"compression pair replacement unexpectedly rare")
        history.append({"fragment_index":new_ref,"left":left,"right":right,
                        "occurrences_replaced":replaced,"estimated_saving_score":best_score})
    final=[]
    for trows in rows_by_table:
        final.append(sum(token_size(r,max_index) for _,seq in trows for r in seq))
    result={
      "status":"ARABIC_COMPOSITE_COMPRESSION_PREFLIGHT_COMPLETE",
      "source_sha256":SHA,"rows":sum(map(len,rows_by_table)),
      "original_fragment_count":old_count,"leaf_fragment_count":3200,
      "composite_fragments_added":len(records)-89,"final_fragment_count":ref_count,
      "initial_bytes_per_table":initial,"compressed_bytes_per_table":final,
      "fits_uint16_per_table":[x<=65535 for x in final],
      "all_four_tables_fit_uint16":all(x<=65535 for x in final),
      "total_initial_bytes":sum(initial),"total_compressed_bytes":sum(final),
      "compression_rounds":len(history),
      "sample_composites":history[:20],
      "limitations":["Read-only feasibility estimate; no package is written.",
        "Composite fragments are hypothetical and require a dedicated serializer and full decoder roundtrip.",
        "This cannot prove that the game accepts the resulting fragment dictionary or renders Arabic correctly.",
        "If tables still exceed UInt16, partitioning remains necessary."]
    }
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print("STATUS:",result["status"])
    print("Rows:",result["rows"])
    print("Fragments:",old_count,"=>",ref_count,"(composites added:",len(records)-89,")")
    print("Compression rounds:",len(history))
    for i,(a,b) in enumerate(zip(initial,final)):
        print(f"TABLE {i}: {a} => {b} bytes | UInt16_fit={b<=65535}")
    print("TOTAL:",sum(initial),"=>",sum(final),"bytes")
    print("ALL_FOUR_TABLES_FIT_UINT16:",result["all_four_tables_fit_uint16"])
    print("Report:",OUT)
if __name__=="__main__": main()
