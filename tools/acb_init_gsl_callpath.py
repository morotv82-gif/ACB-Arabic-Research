#!/usr/bin/env python3
"""Focused bounded disassembly of init_gsl and its call path."""
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PKG="ch.plum.acbrecomp"
MEMBER="lib/arm64-v8a/libhook_impl.so"
OUT=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_init_gsl_callpath.json"

def run(args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=120)
    return p.returncode,p.stdout,p.stderr

def main():
    rc,out,err=run(["cmd","package","path",PKG])
    apks=[x.split(":",1)[1].strip() for x in out.splitlines() if x.startswith("package:")]
    if not apks: raise RuntimeError("APK path unavailable: "+out+err)
    with zipfile.ZipFile(apks[0]) as z: raw=z.read(MEMBER)
    with tempfile.NamedTemporaryFile(prefix="acb_gsl_path_",suffix=".so",delete=False) as f:
        f.write(raw); tmp=Path(f.name)
    try:
        # The exact address is established by prior symbol/string audit.
        ranges=[("init_hook_param_and_init_gsl",0x1c490,0x1c4c8),
                ("hook_android_dlopen_ext_setup",0x1c5a0,0x1c740),
                ("gsl_alloc_hook",0x1cc84,0x1cd00),
                ("gsl_free_hook",0x1cd00,0x1ce60)]
        sections={}
        for name,start,stop in ranges:
            r,d,e=run(["llvm-objdump","-d","--start-address="+hex(start),"--stop-address="+hex(stop),str(tmp)])
            if r: raise RuntimeError(e)
            sections[name]=d.splitlines()
        # Also search exact init_gsl symbol reference and all call/branch instructions.
        refs=[]
        for section,body in sections.items():
            for i,line in enumerate(body):
                if "init_gsl" in line or re.search(r"\bblr\b|\bbl\b",line):
                    refs.append({"section":section,"line":line.strip(),"context":body[max(0,i-3):min(len(body),i+4)]})
        result={"status":"ACB_INIT_GSL_CALLPATH_COMPLETE","read_only":True,
                "library":MEMBER,"size":len(raw),"sections":sections,
                "call_and_init_references":refs,
                "limitations":"Static disassembly only. Register arguments are not runtime values; dynamic dlsym calls and indirect branches require careful interpretation."}
        OUT.parent.mkdir(parents=True,exist_ok=True)
        OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print("STATUS:",result["status"])
        for name,body in sections.items():
            print(f"\n===== {name} =====")
            for line in body: print(line)
        print("\n===== CALL / INIT REFERENCES =====")
        for item in refs:
            print("\n",item["section"],item["line"])
            for line in item["context"]: print(line)
        print("\nREPORT:",OUT)
        print("Read-only; APK and game files unchanged.")
    finally: tmp.unlink(missing_ok=True)

if __name__=="__main__": main()
