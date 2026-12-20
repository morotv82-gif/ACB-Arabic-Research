#!/usr/bin/env python3
"""Focused read-only audit of hook_fopen path fields and bypass constants."""
import json, subprocess, tempfile, zipfile
from pathlib import Path

PKG="ch.plum.acbrecomp"
MEMBER="lib/arm64-v8a/libhook_impl.so"
OUT=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_fopen_config_field_audit.json"

def run(args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=120)
    return p.returncode,p.stdout,p.stderr

def main():
    rc,out,err=run(["cmd","package","path",PKG])
    apks=[x.split(":",1)[1].strip() for x in out.splitlines() if x.startswith("package:")]
    if not apks: raise RuntimeError("APK path unavailable: "+out+err)
    with zipfile.ZipFile(apks[0]) as z: raw=z.read(MEMBER)
    with tempfile.NamedTemporaryFile(prefix="acb_fopen_fields_",suffix=".so",delete=False) as f:
        f.write(raw); tmp=Path(f.name)
    try:
        r1,dis,e1=run(["llvm-objdump","-d","--start-address=0x1ca20","--stop-address=0x1cc84",str(tmp)])
        r2,ro,e2=run(["llvm-objdump","-s","--section=.rodata",str(tmp)])
        r3,sy, e3=run(["llvm-readelf","-SW",str(tmp)])
        if r1 or r2 or r3: raise RuntimeError(e1+e2+e3)
        # Extract instructions that reference literal addresses and the config object.
        relevant=[]
        lines=dis.splitlines()
        for i,line in enumerate(lines):
            if any(t in line for t in ("adrp","add","strncmp","fopen","memmove","memcpy","[x25","[x20")):
                relevant.append(line)
        result={"status":"ACB_FOPEN_CONFIG_FIELD_AUDIT_COMPLETE","read_only":True,
                "library":MEMBER,"size":len(raw),"hook_fopen_range":"0x1ca20-0x1cc84",
                "full_disassembly":lines,"relevant_instructions":relevant,
                "rodata_dump":ro.splitlines(),"section_headers":sy.splitlines(),
                "limitations":"Static analysis only. Literal addresses and std::string layout need interpretation; this does not reveal runtime prefix contents or prove the hook is active."}
        OUT.parent.mkdir(parents=True,exist_ok=True)
        OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print("STATUS:",result["status"])
        print("\n===== HOOK_FOPEN DISASSEMBLY =====")
        for x in lines: print(x)
        print("\n===== READ-ONLY DATA SECTION =====")
        for x in ro.splitlines(): print(x)
        print("\n===== SECTION HEADERS =====")
        for x in sy.splitlines():
            if ".rodata" in x or ".text" in x: print(x)
        print("\nREPORT:",OUT)
        print("Read-only; APK and game files unchanged.")
    finally: tmp.unlink(missing_ok=True)

if __name__=="__main__": main()
