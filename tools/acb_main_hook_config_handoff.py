#!/usr/bin/env python3
"""Inspect libmain_hook.so references to hook_android_dlopen_ext and config-related symbols."""
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PKG="ch.plum.acbrecomp"
MEMBER="lib/arm64-v8a/libmain_hook.so"
OUT=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_main_hook_config_handoff.json"

def run(args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=90)
    return p.returncode,p.stdout,p.stderr

def main():
    rc,out,err=run(["cmd","package","path",PKG])
    apks=[x.split(":",1)[1].strip() for x in out.splitlines() if x.startswith("package:")]
    if not apks: raise RuntimeError("APK path unavailable: "+out+err)
    with zipfile.ZipFile(apks[0]) as z: raw=z.read(MEMBER)
    with tempfile.NamedTemporaryFile(prefix="acb_main_hook_",suffix=".so",delete=False) as f:
        f.write(raw); tmp=Path(f.name)
    try:
        r1,rels,e1=run(["llvm-readelf","-rW",str(tmp)])
        r2,syms,e2=run(["llvm-readelf","-WsW",str(tmp)])
        r3,dis,e3=run(["llvm-objdump","-d",str(tmp)])
        if r1 or r2 or r3: raise RuntimeError(e1+e2+e3)
        target_rels=[x for x in rels.splitlines() if "hook_android_dlopen_ext" in x or "init_hook_param" in x]
        target_syms=[x for x in syms.splitlines() if re.search(r"hook_android_dlopen_ext|init_hook_param|config|param",x,re.I)]
        lines=dis.splitlines()
        callsites=[]
        for i,line in enumerate(lines):
            if re.search(r"\bbl\b.*hook_android_dlopen_ext@plt",line):
                callsites.append({"line":i+1,"context":lines[max(0,i-14):min(len(lines),i+10)]})
        # Keep output focused: relevant strings and callsite contexts, no broad disassembly dump.
        result={"status":"ACB_MAIN_HOOK_CONFIG_HANDOFF_COMPLETE","read_only":True,
                "library":MEMBER,"size":len(raw),
                "target_relocations":target_rels,"target_symbols":target_syms,
                "hook_android_dlopen_ext_callsite_count":len(callsites),
                "callsites":callsites,
                "limitations":"A relocation/callsite audit may identify the wrapper or hook registration path but cannot alone establish runtime config values or the config object's owner."}
        OUT.parent.mkdir(parents=True,exist_ok=True)
        OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print("STATUS:",result["status"])
        print("LIBRARY SIZE:",len(raw))
        print("\nTARGET RELOCATIONS:")
        for x in target_rels: print(x)
        print("\nTARGET SYMBOLS:")
        for x in target_syms: print(x)
        print("\nHOOK CALLSITE COUNT:",len(callsites))
        for n,c in enumerate(callsites,1):
            print(f"\n--- CALLSITE {n} (disassembly line {c['line']}) ---")
            for x in c["context"]: print(x)
        print("\nREPORT:",OUT)
        print("Read-only; APK and game files unchanged.")
    finally: tmp.unlink(missing_ok=True)

if __name__=="__main__": main()
