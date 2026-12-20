#!/usr/bin/env python3
"""Read-only targeted disassembly of ACB Recomp's file redirect hook."""
from __future__ import annotations
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PACKAGE="ch.plum.acbrecomp"
MEMBER="lib/arm64-v8a/libhook_impl.so"
TARGETS=("hook_fopen","init_hook_param","hook_android_dlopen_ext")
OUT=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_hook_fopen_disassembly.json"

def run(args,timeout=45):
    try:
        p=subprocess.run(args,capture_output=True,text=True,timeout=timeout)
        return {"returncode":p.returncode,"stdout":p.stdout,"stderr":p.stderr}
    except Exception as e:
        return {"returncode":999,"stdout":"","stderr":str(e)}

def main():
    p=run(["cmd","package","path",PACKAGE])
    paths=[x.split(":",1)[1].strip() for x in p["stdout"].splitlines() if x.startswith("package:")]
    if not paths: raise RuntimeError("Could not resolve target APK: "+p["stdout"]+p["stderr"])
    apk=Path(paths[0])
    with zipfile.ZipFile(apk) as z: raw=z.read(MEMBER)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(prefix="acb_hook_impl_",suffix=".so",delete=False) as f:
            f.write(raw); tmp=Path(f.name)
        sy=run(["llvm-readelf","-WsW",str(tmp)])
        symbols={}
        for line in sy["stdout"].splitlines():
            m=re.match(r"\s*\d+:\s+([0-9a-fA-F]+)\s+(\d+)\s+FUNC\s+\S+\s+\S+\s+\S+\s+(\S+)",line)
            if m and m.group(3) in TARGETS:
                symbols[m.group(3)]={"address":int(m.group(1),16),"size":int(m.group(2))}
        results=[]
        for name in TARGETS:
            s=symbols.get(name)
            if not s:
                results.append({"symbol":name,"found":False}); continue
            # --disassemble-symbols is supported by the Termux LLVM objdump build;
            # unlike --start-address/--stop-address it is portable across its versions.
            d=run(["llvm-objdump","-d","--disassemble-symbols="+name,str(tmp)])
            results.append({"symbol":name,"found":True,**s,"disassembly":d["stdout"],
                            "returncode":d["returncode"],"stderr":d["stderr"]})
        rel=run(["llvm-readelf","-rW",str(tmp)])
        obj={"status":"ACB_HOOK_FOPEN_DISASSEMBLY_COMPLETE","read_only":True,
             "package":PACKAGE,"library":MEMBER,"library_size":len(raw),"symbols":results,
             "relevant_relocations":[x.strip() for x in rel["stdout"].splitlines()
                 if any(t in x for t in ("fopen","open","stat","access","read","write","hook_"))],
             "limitations":["Disassembly reveals code paths but not runtime activation or actual redirection configuration.",
                            "No APK, library, or game file was modified."]}
        OUT.parent.mkdir(parents=True,exist_ok=True)
        OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print("STATUS:",obj["status"])
        for x in results:
            print("\nSYMBOL:",x["symbol"],"| found:",x["found"],"| address:",x.get("address"),"| size:",x.get("size"))
            print(x.get("disassembly","") or x.get("stderr",""))
            print("RETURN CODE:",x.get("returncode"))
        print("\nRELEVANT RELOCATIONS:")
        for x in obj["relevant_relocations"]: print(x)
        print("\nReport:",OUT)
        print("APK and game files were not modified.")
    finally:
        if tmp and tmp.exists(): tmp.unlink()

if __name__=="__main__": main()
