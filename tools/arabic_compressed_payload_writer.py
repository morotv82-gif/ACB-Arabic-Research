#!/usr/bin/env python3
"""Build a non-destructive Arabic candidate payload from the compressed token plan.

The candidate is locally serialized and independently decoded. It is NOT
injected into DataPC.forge and does not prove game acceptance or RTL rendering.
"""
from __future__ import annotations
import csv, hashlib, json, struct
from pathlib import Path
from french_decode_validation import MARKER, decode_fragments, decode_table

ROOT=Path.home()/"ACB_AR_WORK"
SOURCE=ROOT/"source_corrected"/"LocalizationPackage_French_Subtitles.bin"
AR=ROOT/"github"/"Arabic_Translation_Full.csv"
PLAN=ROOT/"extracted"/"arabic_composite_compression_preflight.json"
OUT=ROOT/"roundtrip_tests"/"Arabic_Translation_Compressed_Candidate.bin"
REPORT=ROOT/"roundtrip_tests"/"Arabic_Translation_Compressed_Candidate.json"
BASE_SHA="fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"

class BuildError(Exception): pass
def need(ok,msg):
    if not ok: raise BuildError(msg)
def sha(b): return hashlib.sha256(b).hexdigest()
def u16(v,label):
    need(0<=v<=65535,f"{label} outside UInt16: {v}")
    return struct.pack(">H",v)
def u32(v,label):
    need(0<=v<=0xffffffff,f"{label} outside UInt32: {v}")
    return struct.pack(">I",v)
def token(ref,m):
    code=ref-1
    need(code>=0,"reserved fragment reference zero")
    if code<m: return bytes([code])
    wide=code+m*255
    if wide<=0xfeff: return struct.pack(">H",wide)
    need(code<=0x7fff,f"fragment reference not encodable: {ref}")
    return b"\xff"+struct.pack(">h",code)
def read_arabic():
    out={}
    with AR.open("r",encoding="utf-8-sig",newline="") as f:
        rd=csv.DictReader(f)
        need({"table","string_id","arabic_text"}.issubset(rd.fieldnames or []),"Arabic CSV schema mismatch")
        for n,r in enumerate(rd,2):
            key=(int(r["table"]),int(r["string_id"]))
            need(key not in out,f"duplicate Arabic key at line {n}")
            out[key]=r.get("arabic_text") or ""
    return out
def main():
    for p in (SOURCE,AR,PLAN): need(p.is_file(),f"missing input: {p}")
    source=SOURCE.read_bytes()
    need(sha(source)==BASE_SHA and len(source)==140554,"immutable French baseline mismatch")
    plan=json.loads(PLAN.read_text(encoding="utf-8"))
    need(plan.get("status")=="ARABIC_COMPOSITE_COMPRESSION_PREFLIGHT_COMPLETE","compression plan incomplete")
    need(plan.get("source_sha256")==BASE_SHA and plan.get("rows")==4925,"compression plan/source mismatch")
    marker=source.find(MARKER)
    need(marker>=0 and source.find(MARKER,marker+1)<0,"indexed marker missing/ambiguous")
    indexed_start=marker+8
    prefix=bytearray(source[:indexed_start])
    olddata=source[indexed_start:]
    need(len(prefix)==164 and len(olddata)>=16,"unexpected source framing")
    tail=olddata[-16:]
    old_indexed=olddata[:-16]
    m,old_count=struct.unpack_from(">HH",old_indexed,0)
    need(old_count==plan["original_fragment_count"],"original fragment count mismatch")
    old_frags=decode_fragments(old_indexed,old_count)
    appended=plan["appended_fragment_records"]
    need(len(appended)==plan["final_fragment_count"]-old_count,"appended fragment count mismatch")
    frag_records=bytearray(old_indexed[4:4+old_count*4])
    for i,rec in enumerate(appended):
        idx=old_count+i
        need(rec["index"]==idx,f"non-contiguous appended fragment {idx}")
        right,left=int(rec["right"]),int(rec["left"])
        if left==0:
            need(0<=right<=0xffff,f"invalid leaf codepoint at {idx}")
        else:
            need(0<=left<idx and 0<=right<idx,f"non-acyclic composite at {idx}")
        frag_records.extend(u16(right,f"fragment {idx} right")+u16(left,f"fragment {idx} left"))
    fragment_count=old_count+len(appended)
    all_frags=decode_fragments(bytes(u16(m,"max index")+u16(fragment_count,"fragment count")+frag_records),fragment_count)
    need(len(all_frags)==plan["final_fragment_count"],"decoded fragment count mismatch")
    rows=plan["encoded_rows_by_source_table"]
    need(len(rows)==4 and sum(map(len,rows))==4925,"compressed row plan dimensions mismatch")
    arabic=read_arabic()
    need(len(arabic)==4925,"Arabic CSV row count mismatch")
    encoded_tables=[]
    for ti,trows in enumerate(rows):
        converted=[]
        for row in trows:
            sid=int(row["string_id"]); refs=[int(x) for x in row["fragment_refs"]]
            need((ti,sid) in arabic,f"compressed plan key absent from Arabic CSV: {ti}/{sid}")
            text=arabic[(ti,sid)]
            need(bool(text.strip()),f"empty Arabic text: {ti}/{sid}")
            need("".join(all_frags[r] for r in refs)==text,f"compressed token sequence mismatch: {ti}/{sid}")
            raw=b"".join(token(r,m) for r in refs)
            need(len(raw)<=65535,f"single string too large: {ti}/{sid}")
            converted.append({"string_id":sid,"raw":raw,"source_table":ti})
        need(converted and all(converted[i]["string_id"]<converted[i+1]["string_id"] for i in range(len(converted)-1)),
             f"IDs not strictly increasing in source table {ti}")
        encoded_tables.append(converted)
    # Split only source table 2, greedily at row boundaries.
    output_tables=[]
    for ti,trows in enumerate(encoded_tables):
        if ti!=2:
            output_tables.append({"source_table":ti,"rows":trows})
            continue
        chunks=[]; cur=[]; used=0
        for row in trows:
            n=len(row["raw"])
            if cur and used+n>65535:
                chunks.append(cur);cur=[];used=0
            cur.append(row);used+=n
        if cur: chunks.append(cur)
        need(len(chunks)==2,f"expected exactly two table-2 partitions, got {len(chunks)}")
        output_tables.extend({"source_table":2,"rows":chunk} for chunk in chunks)
    need(len(output_tables)==5,"expected five output tables")
    # Build each directory and text span.
    dirs=[]; texts=[]; metas=[]
    for oi,t in enumerate(output_tables):
        rr=t["rows"]; first=int(rr[0]["string_id"])
        cumulative=0
        ends=[]
        for row in rr:
            cumulative+=len(row["raw"])
            ends.append(cumulative)
        need(cumulative<=65535,f"output table {oi} text exceeds UInt16")
        directory=bytearray(u16(len(rr)-1,f"table {oi} additional count")+u16(ends[0],f"table {oi} first EndOffset"))
        previous=first
        for row,end in zip(rr[1:],ends[1:]):
            sid=int(row["string_id"])
            need(sid>previous,f"table {oi} IDs not increasing")
            directory.extend(u16(sid-first,f"table {oi} ID delta")+u16(end,f"table {oi} EndOffset"))
            previous=sid
        text=b"".join(row["raw"] for row in rr)
        dirs.append(bytes(directory));texts.append(text)
        metas.append({"source_table":t["source_table"],"first_id":first,"rows":rr,
                      "directory":bytes(directory),"text":text,"text_bytes":len(text)})
    header_size=4+fragment_count*4+2+len(output_tables)*12
    entries_cursor=header_size
    for meta,d in zip(metas,dirs):
        meta["entries_offset"]=entries_cursor
        entries_cursor+=len(d)
    text_cursor=entries_cursor
    for meta,txt in zip(metas,texts):
        meta["text_offset"]=text_cursor
        text_cursor+=len(txt)
    descriptors=bytearray()
    for meta in metas:
        descriptors.extend(u32(meta["first_id"],"descriptor first ID"))
        descriptors.extend(u32(meta["text_offset"],"descriptor text offset"))
        descriptors.extend(u32(meta["entries_offset"],"descriptor entries offset"))
    indexed=bytearray()
    indexed.extend(u16(m,"max index size"))
    indexed.extend(u16(fragment_count,"fragment count"))
    indexed.extend(frag_records)
    indexed.extend(u16(len(metas),"table count"))
    indexed.extend(descriptors)
    for d in dirs: indexed.extend(d)
    for txt in texts: indexed.extend(txt)
    need(len(indexed)==text_cursor,"indexed layout size mismatch")
    # The embedded LE length covers indexed data, excluding the opaque 16-byte tail.
    # The French-only cross-resource audit found that the 4-byte field
    # immediately before the resource-name length correlates exactly with
    # 33 + embedded indexed-data length across all three French resources.
    # Preserve its unknown semantics, but maintain the observed arithmetic
    # invariant for this resized candidate.
    resource_name=b"LocalizationPackage_French_Subtitles"
    name_positions=[]
    q=0
    while True:
        q=source.find(resource_name,q,marker)
        if q<0: break
        name_positions.append(q);q+=1
    need(len(name_positions)==1,"resource-name anchor missing or ambiguous in source prefix")
    unknown_field_pos=name_positions[0]-8
    need(unknown_field_pos>=0 and unknown_field_pos+4<=marker,
         "correlated four-byte field outside prefix")
    old_unknown=struct.unpack_from("<I",source,unknown_field_pos)[0]
    old_embedded=struct.unpack_from("<I",source,marker+4)[0]
    need(old_unknown==33+old_embedded,
         "source prefix field does not match audited 33 + embedded-length relation")
    new_unknown=33+len(indexed)
    need(new_unknown<=0xffffffff,"resized prefix field exceeds UInt32")
    struct.pack_into("<I",prefix,unknown_field_pos,new_unknown)
    struct.pack_into("<I",prefix,marker+4,len(indexed))
    candidate=bytes(prefix)+bytes(indexed)+tail
    # Independent decode and exact row verification.
    outdata=candidate[indexed_start:]
    out_indexed=outdata[:-16]
    out_m,out_fc=struct.unpack_from(">HH",out_indexed,0)
    need((out_m,out_fc)==(m,fragment_count),"candidate header mismatch")
    decoded_frags=decode_fragments(out_indexed,out_fc)
    tcpos=4+out_fc*4
    out_tc=struct.unpack_from(">H",out_indexed,tcpos)[0]
    need(out_tc==5,"candidate table count mismatch")
    descpos=tcpos+2
    seen=set(); verified=0
    for oi,meta in enumerate(metas):
        first,to,eo=struct.unpack_from(">III",out_indexed,descpos+oi*12)
        decoded=decode_table(out_indexed,first,to,eo,out_m,out_m*255,decoded_frags)
        expected=meta["rows"]
        need(len(decoded)==len(expected),f"table {oi} decoded row count mismatch")
        for got,want in zip(decoded,expected):
            sid=int(want["string_id"]); key=(meta["source_table"],sid)
            need(got["string_id"]==sid,f"decoded ID mismatch at output table {oi}")
            need(got["text"]==arabic[key],f"decoded Arabic mismatch at {key}")
            need(key not in seen,f"duplicate output key {key}")
            seen.add(key);verified+=1
    need(seen==set(arabic),"candidate key set differs from Arabic CSV")
    need(candidate[-16:]==tail,"opaque tail changed")
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_bytes(candidate)
    report={
      "status":"ARABIC_COMPRESSED_CANDIDATE_ROUNDTRIP_VERIFIED",
      "source_sha256":BASE_SHA,"candidate_sha256":sha(candidate),
      "source_bytes":len(source),"candidate_bytes":len(candidate),
      "fragment_count":fragment_count,"table_count":out_tc,
      "rows_verified":verified,"source_table_2_partitions":2,
      "table_text_bytes":[x["text_bytes"] for x in metas],
      "opaque_prefix_bytes_preserved_except_embedded_length":len(prefix),
      "opaque_tail_hex_preserved":tail.hex(),
      "embedded_indexed_length":len(indexed),
      "correlated_unknown_field_offset":unknown_field_pos,
      "correlated_unknown_field_old_value":old_unknown,
      "correlated_unknown_field_new_value":new_unknown,
      "observed_relation_33_plus_embedded_length":new_unknown==33+len(indexed),
      "limitations":[
        "Candidate is a rebuilt localization payload only; it has not been inserted into DataPC.forge.",
        "Five-table acceptance by the game is unproven.",
        "Correct Arabic glyph rendering, shaping, BiDi and RTL are unproven.",
        "The 444-byte Forge resource header/index length still requires a separate validated replacement procedure."
      ],
      "output_path":str(OUT)
    }
    REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print("STATUS:",report["status"])
    print("Rows independently decoded:",verified)
    print("Fragments:",fragment_count,"| tables:",out_tc)
    print("Table text bytes:",[x["text_bytes"] for x in metas])
    print("Candidate bytes:",len(candidate))
    print("Candidate SHA-256:",report["candidate_sha256"])
    print("Correlated prefix field:",old_unknown,"=>",new_unknown,
          "| invariant 33 + indexed length:",new_unknown==33+len(indexed))
    print("Output:",OUT)
    print("Report:",REPORT)
if __name__=="__main__":
    try: main()
    except (BuildError,KeyError,TypeError,ValueError,struct.error,OSError) as e:
        raise SystemExit("ARABIC CANDIDATE BUILD FAILED: "+str(e))
