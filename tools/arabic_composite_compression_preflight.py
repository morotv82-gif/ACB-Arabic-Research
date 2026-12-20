#!/usr/bin/env python3
"""Read-only Batched Re-Pair-style Arabic fragment compression feasibility test.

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
    # Batched Re-Pair approximation: count pairs once per round, choose a
    # bounded batch, then rewrite every string in one pass. This avoids the
    # previous O(rounds * full-text * repeated pair scans) bottleneck.
    BATCH=64
    MAX_ROUNDS=500
    while ref_count < LIMIT and len(history) < MAX_ROUNDS:
        counts=Counter()
        for trows in rows_by_table:
            for _,seq in trows:
                counts.update(zip(seq,seq[1:]))
        if not counts: break
        new_cost=token_size(ref_count,max_index)
        ranked=[]
        for pair,freq in counts.items():
            saving=token_size(pair[0],max_index)+token_size(pair[1],max_index)-new_cost
            if saving>0 and freq>=2:
                ranked.append((freq*saving,freq,pair))
        if not ranked: break
        ranked.sort(reverse=True)
        chosen={}
        for _,freq,pair in ranked[:BATCH]:
            if ref_count+len(chosen)>=LIMIT: break
            chosen[pair]=ref_count+len(chosen)
        # One left-to-right pass per sequence; overlapping pairs resolve
        # deterministically in favour of the leftmost selected pair.
        used=set()
        rewritten=[]
        for trows in rows_by_table:
            new_rows=[]
            for sid,seq in trows:
                out=[];i=0
                while i<len(seq):
                    pair=(seq[i],seq[i+1]) if i+1<len(seq) else None
                    if pair in chosen:
                        out.append(chosen[pair]);used.add(pair);i+=2
                    else:
                        out.append(seq[i]);i+=1
                new_rows.append((sid,out))
            rewritten.append(new_rows)
        if not used: break
        # Compact references so unused candidates never consume dictionary IDs.
        ordered=sorted(used,key=lambda p:chosen[p])
        remap={p:ref_count+i for i,p in enumerate(ordered)}
        for p in ordered:
            records.append((p[1],p[0]))
        ref_count+=len(ordered)
        for ti,trows in enumerate(rewritten):
            for ri,(sid,seq) in enumerate(trows):
                trows[ri]=(sid,[remap.get(next((p for p,v in chosen.items() if v==r),None),r)
                                if r in chosen.values() else r for r in seq])
            rows_by_table[ti]=trows
        history.append({"round":len(history)+1,"composites_added":len(ordered),
                        "candidate_pairs":len(ranked),"references":ref_count})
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
      "appended_fragment_records":[
        {"index":old_count+i,"right":right,"left":left}
        for i,(right,left) in enumerate(records)
      ],
      "encoded_rows_by_source_table":[
        [{"string_id":sid,"fragment_refs":seq} for sid,seq in trows]
        for trows in rows_by_table
      ],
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
