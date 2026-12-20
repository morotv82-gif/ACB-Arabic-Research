#!/usr/bin/env python3
"""Read-only follow-up: inspect redirect-hook wrapper, config handoff and path literals."""
from __future__ import annotations
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PACKAGE="ch.plum.acbrecomp"
MEMBERS=("lib/arm64-v8a/libfile_redirect_hook.so","lib/arm64-v8a/libhook_impl.so")
OUT=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_redirect_config_audit.json"

def run(args,timeout=45):
    try:
        p=subprocess.run(args,capture_output=True,text=True,timeout=timeout)
        return {"returncode":p.returncode,"stdout":p.stdout,"stderr":p.stderr}
    except Exception as e:
        return {"returncode":999,"stdout":"","stderr":str(e)}

def inspect(path,raw):
    tmp=None
    with tempfile.NamedTemporaryFile(prefix="acb_redirect_",suffix=".so",delete=False) as f:
        f.write(raw); tmp=Path(f.name)
    try:
        sy=run(["llvm-readelf","-WsW",str(tmp)])
        rel=run(["llvm-readelf","-rW",str(tmp)])
        dis=run(["llvm-objdump","-d",str(tmp)])
        ro=run(["llvm-objdump","-s","--section=.rodata",str(tmp)])
        st=run(["strings","-a","-t","x",str(tmp)])
        # Keep only likely configuration/path-related strings, with offsets.
        string_hits=[x.strip() for x in st["stdout"].splitlines()
                     if re.search(r"(/|\\\\|data|files|storage|redirect|path|hook|forge|asset|cache|obb|external|internal)",x,re.I)]
        return {"member":path,"size":len(raw),
                "symbols":[x.strip() for x in sy["stdout"].splitlines()
                           if re.search(r"init_hook_param|hook_fopen|fopen|open|redirect",x,re.I)][:100],
                "relocations":[x.strip() for x in rel["stdout"].splitlines()
                               if re.search(r"init_hook_param|hook_fopen|fopen|open|redirect",x,re.I)][:100],
                "disassembly":dis["stdout"] if "file_redirect_hook" in path else "",
                "rodata":ro["stdout"],
                "strings":string_hits[:100],
                "errors":{k:v["stderr"][-1000:] for k,v in (("symbols",sy),("relocations",rel),("disassembly",dis),("rodata",ro),("strings",st)) if v["returncode"] not in (0,)}
        }
    finally:
        tmp.unlink(missing_ok=True)

def main():
    q=run(["cmd","package","path",PACKAGE])
    paths=[x.split(":",1)[1].strip() for x in q["stdout"].splitlines() if x.startswith("package:")]
    if not paths: raise RuntimeError("Cannot resolve APK: "+q["stdout"]+q["stderr"])
    apk=Path(paths[0])
    with zipfile.ZipFile(apk) as z:
        results=[inspect(m,z.read(m)) for m in MEMBERS]
    obj={"status":"ACB_REDIRECT_CONFIG_AUDIT_COMPLETE","read_only":True,
         "package":PACKAGE,"apk":str(apk),"libraries":results,
         "limitations":["The hook code and literals do not establish the runtime configuration values.",
                        "No runtime hook state was changed; no APK or game files were modified."]}
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("STATUS:",obj["status"])
    for x in results:
        print("\n==========",x["member"],"==========")
        print("SIZE:",x["size"])
        print("\nSYMBOLS:")
        for s in x["symbols"]: print(s)
        print("\nRELOCATIONS:")
        for s in x["relocations"]: print(s)
        if x["disassembly"]:
            print("\nFULL DISASSEMBLY:")
            print(x["disassembly"])
        print("\nRODATA:")
        print(x["rodata"])
        print("\nFILTERED STRINGS:")
        for s in x["strings"]: print(s)
        for k,v in x["errors"].items(): print("ERROR",k,v)
    print("\nREPORT:",OUT)
    print("Read-only; APK and game files unchanged.")

if __name__=="__main__": main()
