#!/usr/bin/env python3
"""Read-only audit of ACB Recomp APK hook libraries for file/VFS redirection clues."""
from __future__ import annotations
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PACKAGE="ch.plum.acbrecomp"
CANDIDATES=("lib/arm64-v8a/libfile_redirect_hook.so",
            "lib/arm64-v8a/libhook_impl.so",
            "lib/arm64-v8a/libmain_hook.so",
            "lib/arm64-v8a/libgsl_alloc_hook.so")
TERMS=re.compile(r"(redirect|file.?open|openat|fopen|freopen|stat|access|readlink|realpath|mmap|munmap|dlopen|android_dlopen|zip|archive|forge|vfs|overlay|mount|asset|path|hook|AAsset|FILE\b|fread|fwrite|opendir|readdir)",re.I)
OUT=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_hook_fileio_audit.json"

def run(args,timeout=30):
    try:
        p=subprocess.run(args,capture_output=True,text=True,timeout=timeout)
        return {"returncode":p.returncode,"stdout":p.stdout,"stderr":p.stderr}
    except Exception as e:
        return {"returncode":999,"stdout":"","stderr":str(e)}

def main():
    q=run(["cmd","package","path",PACKAGE])
    apk_paths=[x.split(":",1)[1].strip() for x in q["stdout"].splitlines() if x.startswith("package:")]
    if not apk_paths:
        raise RuntimeError("Could not resolve APK path: "+q["stdout"]+" "+q["stderr"])
    apk=Path(apk_paths[0])
    if not apk.is_file():
        raise RuntimeError("APK path is not readable: "+str(apk))
    results=[]
    with zipfile.ZipFile(apk) as z:
        present=set(z.namelist())
        for member in CANDIDATES:
            item={"member":member,"present":member in present}
            if member not in present:
                results.append(item); continue
            raw=z.read(member)
            item["size"]=len(raw)
            tmp=None
            try:
                with tempfile.NamedTemporaryFile(prefix="acb_hook_audit_",suffix=".so",delete=False) as f:
                    f.write(raw); tmp=Path(f.name)
                dyn=run(["llvm-readelf","-dW",str(tmp)])
                syms=run(["llvm-readelf","-WsW",str(tmp)])
                rel=run(["llvm-readelf","-rW",str(tmp)])
                strings=run(["strings","-a",str(tmp)],timeout=45)
                item["dynamic_returncode"]=dyn["returncode"]
                item["needed"]=[ln.strip() for ln in dyn["stdout"].splitlines() if "(NEEDED)" in ln]
                sym_lines=[ln.strip() for ln in syms["stdout"].splitlines() if TERMS.search(ln)]
                rel_lines=[ln.strip() for ln in rel["stdout"].splitlines() if TERMS.search(ln)]
                string_lines=[ln.strip() for ln in strings["stdout"].splitlines() if TERMS.search(ln)]
                item["matching_symbol_lines"]=sym_lines[:100]
                item["matching_relocation_lines"]=rel_lines[:100]
                item["matching_strings"]=list(dict.fromkeys(string_lines))[:140]
                item["match_counts"]={"symbols":len(sym_lines),"relocations":len(rel_lines),"strings":len(string_lines)}
                item["errors"]={k:v["stderr"][-1200:] for k,v in (("dynamic",dyn),("symbols",syms),("relocations",rel),("strings",strings)) if v["returncode"] not in (0,)}
            finally:
                if tmp and tmp.exists(): tmp.unlink()
            results.append(item)
    report={"status":"ACB_HOOK_FILEIO_AUDIT_COMPLETE","read_only":True,
            "package":PACKAGE,"apk_path":str(apk),"libraries":results,
            "limitations":[
                "String and symbol matches are leads, not proof that a hook is active at runtime.",
                "No APK, native library, or game resource was modified.",
                "This scan does not inspect runtime-loaded code or dynamically generated paths."
            ]}
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("STATUS:",report["status"],"| APK:",apk)
    for x in results:
        print("\nLIBRARY:",x["member"],"| present:",x["present"],"| size:",x.get("size"))
        if not x["present"]: continue
        print("NEEDED:",x.get("needed",[]))
        print("MATCH COUNTS:",x.get("match_counts",{}))
        for label,key in (("SYMBOLS","matching_symbol_lines"),("RELOCATIONS","matching_relocation_lines"),("STRINGS","matching_strings")):
            print(label+":")
            for line in x.get(key,[]): print(" ",line)
        for k,v in x.get("errors",{}).items(): print("ERROR",k,":",v)
    print("\nReport:",OUT)
    print("APK and game files were not modified.")

if __name__=="__main__": main()
