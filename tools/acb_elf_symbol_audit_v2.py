#!/usr/bin/env python3
"""Read-only ELF dynamic/symbol inspection from APK member bytes via stdin."""
from __future__ import annotations
import json, re, shutil, subprocess, zipfile
from pathlib import Path

APK = "/data/app/~~mCowbp0s9rYS14EgekXeXw==/ch.plum.acbrecomp-1DHJO9DGHoAp_MGVZn7JrQ==/base.apk"
LIBS = ["lib/arm64-v8a/libacbrecomp.so", "lib/arm64-v8a/libhook_impl.so"]
PAT = re.compile(r"(harfbuzz|hb_[A-Za-z0-9_]*|freetype|FT_[A-Za-z0-9_]*|fribidi|ubidi|ubrk|ushape|u_shape|icu|bidi|glyph|fontconfig|Fc[A-Za-z0-9_]*|textlayout|shaping)", re.I)

def tool(args, data):
    try:
        p=subprocess.run(args,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=120)
        return {"returncode":p.returncode,"stdout":p.stdout.decode("utf-8","replace"),"stderr":p.stderr.decode("utf-8","replace")}
    except Exception as e:
        return {"returncode":999,"stdout":"","stderr":str(e)}

def main():
    out=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_elf_symbol_audit.json"
    report={"status":"ACB_ELF_SYMBOL_AUDIT_COMPLETE","read_only":True,"apk_extraction":False,"apk":APK,"libraries":[]}
    report["tools"]={x:shutil.which(x) for x in ("llvm-readelf","readelf","llvm-nm","nm")}
    with zipfile.ZipFile(APK) as z:
        entries=set(z.namelist())
        for name in LIBS:
            item={"name":name,"present":name in entries}
            if name in entries:
                data=z.read(name)
                dyn=tool(["llvm-readelf","-d","-"],data)
                syms=tool(["llvm-readelf","-Ws","-"],data)
                undef=tool(["llvm-nm","-D","--undefined-only","-"],data)
                relevant=[]
                for label,res in (("dynamic",dyn),("symbols",syms),("undefined",undef)):
                    lines=[ln.strip() for ln in res["stdout"].splitlines() if PAT.search(ln)]
                    relevant.extend({"source":label,"line":ln[:500]} for ln in lines[:300])
                item.update({"size":len(data),"dynamic_returncode":dyn["returncode"],"dynamic_stderr":dyn["stderr"][:1000],
                    "dynamic_preview":dyn["stdout"][:5000],"symbols_returncode":syms["returncode"],
                    "symbols_stderr":syms["stderr"][:1000],"undefined_returncode":undef["returncode"],
                    "undefined_stderr":undef["stderr"][:1000],"relevant_symbol_lines":relevant,
                    "warning":"Only positive symbol/dependency matches are evidence; stripped or statically linked code may not expose names."})
            report["libraries"].append(item)
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("STATUS:",report["status"])
    print("Tools:",report["tools"])
    for x in report["libraries"]:
        print("\nLIBRARY:",x["name"],"| present:",x["present"])
        if "size" in x:
            print("SIZE:",x["size"],"dynamic rc:",x["dynamic_returncode"],"symbols rc:",x["symbols_returncode"],"undefined rc:",x["undefined_returncode"])
            for k in ("dynamic_stderr","symbols_stderr","undefined_stderr"):
                if x[k]: print(k+":",x[k][:500])
            print("DYNAMIC PREVIEW:\n",x["dynamic_preview"][:2500])
            print("RELEVANT SYMBOL LINES:")
            for m in x["relevant_symbol_lines"][:120]: print(m["source"]+":",m["line"])
    print("\nReport:",out)
    print("No APK members were written to disk; APK and game files were not modified.")

if __name__=="__main__": main()
