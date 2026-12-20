#!/usr/bin/env python3
"""Print only PLT stubs corresponding to selected helper JUMP_SLOT relocations."""
from __future__ import annotations
import re, shutil, subprocess, tempfile, zipfile
from pathlib import Path

APK = "/data/app/~~mCowbp0s9rYS14EgekXeXw==/ch.plum.acbrecomp-1DHJO9DGHoAp_MGVZn7JrQ==/base.apk"
LIB = "lib/arm64-v8a/libacbrecomp.so"
TARGETS = ("tm_gwstrdup_utf8", "tm_u2w", "tm_utf8_to_utf16")

def run(args):
    p=subprocess.run(args,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    if p.returncode: raise RuntimeError(p.stdout)
    return p.stdout

def main():
    objdump=shutil.which("llvm-objdump") or shutil.which("objdump")
    readelf=shutil.which("llvm-readelf") or shutil.which("readelf")
    if not objdump or not readelf:
        raise RuntimeError("Need llvm-objdump/objdump and llvm-readelf/readelf")
    with zipfile.ZipFile(APK) as z: raw=z.read(LIB)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(prefix="acb_target_plt_",suffix=".so",delete=False) as f:
            f.write(raw); tmp=f.name
        rel=run([readelf,"-rW",tmp])
        dis=run([objdump,"-d","--section=.plt",tmp])
        target_reloc={}
        for line in rel.splitlines():
            for name in TARGETS:
                if name in line and "JUMP_SLOT" in line:
                    m=re.match(r"\s*([0-9a-fA-F]+)\s+",line)
                    if m: target_reloc[name]=int(m.group(1),16)
        missing=[n for n in TARGETS if n not in target_reloc]
        if missing: raise RuntimeError("Missing JUMP_SLOT relocation(s): "+", ".join(missing))
        # Parse symbol-labelled PLT blocks; report only target labels.
        blocks=[]
        current=None
        for line in dis.splitlines():
            m=re.match(r"^([0-9a-fA-F]+)\s+<([^>]+)>:\s*$",line.strip())
            if m:
                if current: blocks.append(current)
                current={"address":int(m.group(1),16),"label":m.group(2),"lines":[]}
            elif current and line.strip():
                current["lines"].append(line.rstrip())
        if current: blocks.append(current)
        print("STATUS: ACB_TARGET_PLT_STUBS_COMPLETE")
        print("Library bytes:",len(raw))
        for name,got in target_reloc.items():
            print("\nTARGET:",name,"GOT/JUMP_SLOT:",hex(got))
            # GNU/LLVM objdump labels are authoritative when present.
            matches=[b for b in blocks if name+"@plt" in b["label"] or b["label"]==name]
            if matches:
                for b in matches:
                    print("PLT address:",hex(b["address"]),"label:",b["label"])
                    print("\n".join(b["lines"]))
            else:
                print("No named PLT label found in .plt disassembly; relocation exists, stub naming/layout needs alternate mapping.")
        print("\nTemporary ELF removed; APK and game files were not modified.")
    finally:
        if tmp: Path(tmp).unlink(missing_ok=True)

if __name__=="__main__": main()
