#!/usr/bin/env python3
"""Read-only cross-APK audit for redirect config origin and property getter callsites."""
from __future__ import annotations
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PACKAGE="ch.plum.acbrecomp"
OUT=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_redirect_runtime_origin_deep_audit.json"
LIB_PREFIX="lib/arm64-v8a/"
LIBS=("libacbrecomp.so","libfile_redirect_hook.so","libgsl_alloc_hook.so",
      "libhook_impl.so","libmain_hook.so","libvulkan_turnip.so")
KEY=re.compile(rb"system_property|property_get|persist\.|debug\.|redirect|overlay|prefix|externalFilesDir|filesDir|nativeLibraryDir|loadLibrary|libmain_hook|libhook_impl|hook_fopen|init_hook_param|/storage/|/sdcard/|/data/user|/data/data",re.I)

def run(args,timeout=120):
    try:
        p=subprocess.run(args,capture_output=True,text=True,timeout=timeout)
        return {"rc":p.returncode,"out":p.stdout,"err":p.stderr}
    except Exception as e:return {"rc":999,"out":"","err":str(e)}

def main():
    p=run(["cmd","package","path",PACKAGE])
    apks=[x.split(":",1)[1].strip() for x in p["out"].splitlines() if x.startswith("package:")]
    if not apks:raise RuntimeError("APK path unavailable: "+p["out"]+p["err"])
    apk=Path(apks[0]); lib_reports=[]; dex_hits=[]
    with zipfile.ZipFile(apk) as z:
        names=z.namelist()
        dex_names=[n for n in names if re.fullmatch(r"classes(\\d*)\\.dex",Path(n).name)]
        for dn in dex_names:
            raw=z.read(dn)
            hits=[]
            for m in re.finditer(rb"[\\x20-\\x7e]{4,}",raw):
                s=m.group(0)
                if KEY.search(s):hits.append({"offset":hex(m.start()),"text":s[:220].decode("ascii","replace")})
            dex_hits.append({"dex":dn,"size":len(raw),"hits":hits[:250],"truncated":len(hits)>250})
        for short in LIBS:
            member=LIB_PREFIX+short
            if member not in names:continue
            raw=z.read(member)
            with tempfile.NamedTemporaryFile(prefix="acb_origin_",suffix=".so",delete=False) as f:
                f.write(raw); tmp=Path(f.name)
            try:
                sy=run(["llvm-readelf","-WsW",str(tmp)])
                rel=run(["llvm-readelf","-rW",str(tmp)])
                dis=run(["llvm-objdump","-d",str(tmp)],timeout=180)
                sym_lines=[x.strip() for x in sy["out"].splitlines()
                           if re.search(r"__system_property_get|init_hook_param|hook_android_dlopen_ext|hook_fopen|property_get|setenv|getenv",x,re.I)]
                rel_lines=[x.strip() for x in rel["out"].splitlines()
                           if re.search(r"__system_property_get|init_hook_param|hook_android_dlopen_ext|hook_fopen|property_get|setenv|getenv",x,re.I)]
                callsites=[]
                lines=dis["out"].splitlines()
                # Find BL/BLR references specifically naming the property getter PLT entry.
                for i,line in enumerate(lines):
                    if re.search(r"\\bbl\\s+.*<__system_property_get(?:@plt)?>",line):
                        callsites.append({"call":line.strip(),"context":[x.rstrip() for x in lines[max(0,i-7):min(len(lines),i+5)] ]})
                string_hits=[]
                for m in re.finditer(rb"[\\x20-\\x7e]{5,}",raw):
                    s=m.group(0)
                    if KEY.search(s):string_hits.append({"offset":hex(m.start()),"text":s[:200].decode("ascii","replace")})
                lib_reports.append({
                    "library":member,"size":len(raw),
                    "symbol_hits":sym_lines[:100],"relocation_hits":rel_lines[:100],
                    "property_get_direct_callsite_count":len(callsites),"property_get_callsites":callsites[:80],
                    "relevant_strings":string_hits[:180],"disassembly_rc":dis["rc"],
                    "errors":{k:v["err"][-1200:] for k,v in (("symbols",sy),("relocations",rel),("disassembly",dis)) if v["rc"]!=0}
                })
            finally:tmp.unlink(missing_ok=True)
    obj={"status":"ACB_REDIRECT_RUNTIME_ORIGIN_DEEP_AUDIT_COMPLETE","read_only":True,
         "package":PACKAGE,"apk":str(apk),"native_libraries":lib_reports,
         "dex_files":dex_hits,
         "limitations":["Static APK scan only; no runtime memory or execution tracing.",
                        "DEX printable-string scan can miss encoded or constructed strings.",
                        "No game resources, APK entries, or installed files are modified."]}
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\\n",encoding="utf-8")
    print("STATUS:",obj["status"])
    print("DEX FILES:",len(dex_hits))
    for d in dex_hits:
        print("\\nDEX:",d["dex"],"| size:",d["size"],"| relevant strings:",len(d["hits"]))
        for h in d["hits"]:print(h["offset"],h["text"])
        if d["truncated"]:print("... truncated")
    for lib in lib_reports:
        print("\\n###",lib["library"],"| size:",lib["size"])
        print("SYMBOLS:")
        for x in lib["symbol_hits"]:print(x)
        print("RELOCATIONS:")
        for x in lib["relocation_hits"]:print(x)
        print("PROPERTY_GET DIRECT CALLS:",lib["property_get_direct_callsite_count"])
        for c in lib["property_get_callsites"]:
            print("--",c["call"])
            for x in c["context"]:print(x)
        print("RELEVANT STRINGS:")
        for x in lib["relevant_strings"]:print(x["offset"],x["text"])
        for k,v in lib["errors"].items():print("ERROR",k,v)
    print("\\nREPORT:",OUT)
    print("Read-only; APK and game files unchanged.")

if __name__=="__main__":main()
