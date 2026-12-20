#!/usr/bin/env python3
"""Read-only ELF relocation and data-pointer xref scan for ACB Recomp helpers."""
from __future__ import annotations
import json, struct, zipfile
from pathlib import Path

APK = "/data/app/~~mCowbp0s9rYS14EgekXeXw==/ch.plum.acbrecomp-1DHJO9DGHoAp_MGVZn7JrQ==/base.apk"
LIB = "lib/arm64-v8a/libacbrecomp.so"
TARGET_NAMES = ["tm_gwstrdup_utf8", "tm_u2w", "tm_utf8_to_utf16"]

def cstr(buf, pos):
    if pos < 0 or pos >= len(buf):
        return ""
    end = buf.find(b"\0", pos)
    return buf[pos:end if end >= 0 else len(buf)].decode("utf-8", "replace")

def parse(data):
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise ValueError("Expected ELF64 little-endian")
    eh = struct.unpack_from("<16sHHIQQQIHHHHHH", data, 0)
    phoff, shoff = eh[5], eh[6]
    phentsize, phnum = eh[9], eh[10]
    shentsize, shnum, shstrndx = eh[11], eh[12], eh[13]
    phdrs = []
    for i in range(phnum):
        p = struct.unpack_from("<IIQQQQQQ", data, phoff + i * phentsize)
        phdrs.append({"type":p[0],"flags":p[1],"offset":p[2],"vaddr":p[3],"filesz":p[5],"memsz":p[6]})
    shdrs = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + i * shentsize) for i in range(shnum)]
    shstr = shdrs[shstrndx]
    shnames = data[shstr[4]:shstr[4]+shstr[5]]
    sections = []
    for i,s in enumerate(shdrs):
        sections.append({"index":i,"name":cstr(shnames,s[0]),"type":s[1],"flags":s[2],"addr":s[3],
                         "offset":s[4],"size":s[5],"link":s[6],"info":s[7],"entsize":s[9]})
    symbols_by_section = {}
    target_symbols = {}
    for sec in sections:
        if sec["type"] not in (2,11) or not sec["entsize"] or sec["link"] >= len(sections):
            continue
        st = sections[sec["link"]]
        strtab = data[st["offset"]:st["offset"]+st["size"]]
        syms=[]
        for pos in range(sec["offset"],sec["offset"]+sec["size"],sec["entsize"]):
            if pos+24 > len(data): break
            name,info,other,shndx,value,size = struct.unpack_from("<IBBHQQ",data,pos)
            item={"name":cstr(strtab,name),"value":value,"size":size,"info":info,"shndx":shndx}
            syms.append(item)
            if item["name"] in TARGET_NAMES and value:
                target_symbols.setdefault(item["name"],[]).append(item)
        symbols_by_section[sec["index"]]=syms
    return phdrs,sections,symbols_by_section,target_symbols

def main():
    with zipfile.ZipFile(APK) as z:
        data=z.read(LIB)
    phdrs,sections,symtabs,target_symbols=parse(data)
    missing=[n for n in TARGET_NAMES if n not in target_symbols]
    if missing:
        raise RuntimeError("Missing target symbols: "+", ".join(missing))
    # Report relocation entries whose symbol index resolves to one of the target helpers.
    reloc_hits={n:[] for n in TARGET_NAMES}
    relocation_sections=[]
    for sec in sections:
        if sec["type"] not in (4,9) or not sec["entsize"] or sec["link"] not in symtabs:
            continue
        syms=symtabs[sec["link"]]
        relocation_sections.append({"name":sec["name"],"type":sec["type"],"entries":sec["size"]//sec["entsize"]})
        is_rela=sec["type"]==4
        for pos in range(sec["offset"],sec["offset"]+sec["size"],sec["entsize"]):
            if is_rela:
                if pos+24>len(data): break
                r_offset,r_info,r_addend=struct.unpack_from("<QQq",data,pos)
            else:
                if pos+16>len(data): break
                r_offset,r_info=struct.unpack_from("<QQ",data,pos)
                r_addend=None
            sym_index=r_info>>32
            r_type=r_info & 0xffffffff
            if sym_index < len(syms):
                sym=syms[sym_index]
                if sym["name"] in reloc_hits:
                    reloc_hits[sym["name"]].append({"section":sec["name"],"offset":hex(r_offset),
                        "type":r_type,"symbol_index":sym_index,"addend":r_addend})
    # Look for exact in-file 64-bit pointers to each helper address in non-executable PT_LOAD segments.
    pointer_hits={n:[] for n in TARGET_NAMES}
    exec_ranges=[(p["offset"],p["offset"]+p["filesz"]) for p in phdrs if p["type"]==1 and (p["flags"]&1)]
    for p in phdrs:
        if p["type"]!=1 or (p["flags"]&1) or not p["filesz"]:
            continue
        start,end=p["offset"],p["offset"]+p["filesz"]
        for name,items in target_symbols.items():
            addresses={x["value"] for x in items}
            for addr in addresses:
                needle=struct.pack("<Q",addr)
                pos=data.find(needle,start,end)
                while pos!=-1:
                    pointer_hits[name].append({"file_offset":hex(pos),"segment_vaddr":hex(p["vaddr"]+(pos-start)),
                                               "target":hex(addr)})
                    pos=data.find(needle,pos+1,end)
    report={
        "status":"ACB_HELPER_RELOCATION_XREF_SCAN_COMPLETE","read_only":True,"apk_members_written":False,
        "architecture":"AArch64 ELF64 little-endian","library_bytes":len(data),
        "target_symbols":{n:[hex(x["value"]) for x in target_symbols[n]] for n in TARGET_NAMES},
        "relocation_sections":relocation_sections,
        "target_relocations":reloc_hits,
        "non_executable_exact_pointer_references":pointer_hits,
        "limitations":"This detects symbol-based ELF relocations and exact absolute 64-bit pointers in non-executable load segments. It does not resolve register dataflow, ADRP/LDR/BLR call sequences, computed pointers, or runtime-generated references."
    }
    out=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_helper_relocation_xrefs.json"
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("STATUS:",report["status"],"| relocation sections:",len(relocation_sections))
    for n in TARGET_NAMES:
        print("\nTARGET:",n,"| symbol relocations:",len(reloc_hits[n]),"| exact data pointers:",len(pointer_hits[n]))
        for h in reloc_hits[n][:30]: print(" RELOC",h)
        for h in pointer_hits[n][:30]: print(" PTR",h)
    print("\nReport:",out)
    print("APK and game files were not modified.")

if __name__=="__main__":
    main()
