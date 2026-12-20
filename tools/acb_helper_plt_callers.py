#!/usr/bin/env python3
"""Find AArch64 BL callsites targeting the PLT stubs of ACB UTF helpers."""
from __future__ import annotations
import json, struct, zipfile
from pathlib import Path

APK = "/data/app/~~mCowbp0s9rYS14EgekXeXw==/ch.plum.acbrecomp-1DHJO9DGHoAp_MGVZn7JrQ==/base.apk"
LIB = "lib/arm64-v8a/libacbrecomp.so"
TARGET_PLT = {
    "tm_gwstrdup_utf8": 0x1885E0A0,
    "tm_u2w": 0x1885E0E0,
    "tm_utf8_to_utf16": 0x1885E4E0,
}
MASK64=(1<<64)-1

def parse_elf(data):
    if data[:4]!=b"\x7fELF" or data[4]!=2 or data[5]!=1:
        raise ValueError("Expected ELF64 little-endian")
    eh=struct.unpack_from("<16sHHIQQQIHHHHHH",data,0)
    phoff,shoff=eh[5],eh[6]
    phentsize,phnum=eh[9],eh[10]
    shentsize,shnum,shstrndx=eh[11],eh[12],eh[13]
    segments=[]
    for i in range(phnum):
        p=struct.unpack_from("<IIQQQQQQ",data,phoff+i*phentsize)
        if p[0]==1 and (p[1]&1) and p[5]:
            segments.append((p[2],p[3],p[5]))
    sections=[struct.unpack_from("<IIQQQQIIQQ",data,shoff+i*shentsize) for i in range(shnum)]
    shstr=sections[shstrndx]
    names=data[shstr[4]:shstr[4]+shstr[5]]
    def cstr(buf,pos):
        if pos<0 or pos>=len(buf): return ""
        end=buf.find(b"\0",pos)
        return buf[pos:end if end>=0 else len(buf)].decode("utf-8","replace")
    funcs=[]
    for sec in sections:
        if sec[1] not in (2,11) or not sec[9] or sec[6]>=len(sections): continue
        st=sections[sec[6]]
        strtab=data[st[4]:st[4]+st[5]]
        for pos in range(sec[4],sec[4]+sec[5],sec[9]):
            if pos+24>len(data): break
            st_name,st_info,st_other,st_shndx,st_value,st_size=struct.unpack_from("<IBBHQQ",data,pos)
            if (st_info&0xf)==2 and st_value and st_size:
                funcs.append((st_value,st_value+st_size,cstr(strtab,st_name),st_shndx))
    return segments,funcs

def main():
    with zipfile.ZipFile(APK) as z: data=z.read(LIB)
    segments,funcs=parse_elf(data)
    hits={n:[] for n in TARGET_PLT}
    for fileoff,vaddr,size in segments:
        blob=data[fileoff:fileoff+size]
        # AArch64 instructions are aligned relative to the virtual address.
        start=(4-(vaddr%4))%4
        for rel in range(start,len(blob)-3,4):
            insn=struct.unpack_from("<I",blob,rel)[0]
            if (insn&0xfc000000)!=0x94000000: continue
            imm=insn&0x03ffffff
            if imm&0x02000000: imm-=0x04000000
            pc=vaddr+rel
            dest=(pc+(imm<<2))&MASK64
            for name,target in TARGET_PLT.items():
                if dest==target:
                    caller=next((f for f in funcs if f[0]<=pc<f[1]),None)
                    hits[name].append({
                        "call_site":hex(pc),"caller":caller[2] if caller else None,
                        "caller_start":hex(caller[0]) if caller else None,
                        "instruction":hex(insn),"plt_target":hex(target)
                    })
    report={
        "status":"ACB_HELPER_PLT_CALLER_SCAN_COMPLETE","read_only":True,
        "apk_members_written":False,"architecture":"AArch64",
        "library_bytes":len(data),"executable_segments":len(segments),
        "function_symbols":len(funcs),
        "plt_targets":{k:hex(v) for k,v in TARGET_PLT.items()},
        "caller_counts":{k:len(v) for k,v in hits.items()},
        "callers":hits,
        "limitation":"Finds direct BL calls to the known PLT stub addresses only. Does not resolve BR/BLR register dataflow, computed branches, tail calls, or stripped/inlined callers."
    }
    out=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_helper_plt_callers.json"
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("STATUS:",report["status"],"| function symbols:",len(funcs),"| executable segments:",len(segments))
    for name in TARGET_PLT:
        print("\nTARGET:",name,"PLT:",hex(TARGET_PLT[name]),"| callers:",len(hits[name]))
        for h in hits[name][:150]:
            print(" ",h["call_site"],"caller=",h["caller"],"caller_start=",h["caller_start"])
    print("\nReport:",out)
    print("APK and game files were not modified.")

if __name__=="__main__": main()
