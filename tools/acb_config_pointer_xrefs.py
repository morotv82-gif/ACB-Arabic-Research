#!/usr/bin/env python3
"""Find code paths that read/write the hook configuration pointer at 0x4b500."""
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PKG="ch.plum.acbrecomp"
MEMBER="lib/arm64-v8a/libhook_impl.so"
OUT=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_config_pointer_xrefs.json"

def run(args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=90)
    return p.returncode,p.stdout,p.stderr

def main():
    rc,out,err=run(["cmd","package","path",PKG])
    apks=[x.split(":",1)[1].strip() for x in out.splitlines() if x.startswith("package:")]
    if not apks: raise RuntimeError("APK path unavailable: "+out+err)
    with zipfile.ZipFile(apks[0]) as z: raw=z.read(MEMBER)
    with tempfile.NamedTemporaryFile(prefix="acb_cfg_xref_",suffix=".so",delete=False) as f:
        f.write(raw); tmp=Path(f.name)
    try:
        rc,dis,derr=run(["llvm-objdump","-d",str(tmp)])
        if rc: raise RuntimeError(derr)
        lines=dis.splitlines()
        hits=[]
        for i,line in enumerate(lines):
            # Direct accesses to [register, #0x500] are relevant only if
            # that register was recently loaded with page 0x4b000.
            m=re.search(r"\badrp\s+(x\d+),\s*0x4b000\b",line)
            if not m: continue
            reg=m.group(1)
            for j in range(i+1,min(i+18,len(lines))):
                if re.search(r"\b(?:ldr|str|ldur|stur|ldp|stp)\b.*\["+reg+r",\s*#0x500\]",lines[j]):
                    lo=max(i-5,j-4); hi=min(len(lines),j+5)
                    hits.append({"adrp_line":i+1,"access_line":j+1,"register":reg,"context":lines[lo:hi]})
        # Include the initializer itself and exact symbol headers for interpretation.
        symrc,sym,symerr=run(["llvm-readelf","-WsW",str(tmp)])
        symbols=[x for x in sym.splitlines() if re.search(r"\b(init_hook_param|hook_fopen|hook_android_dlopen_ext)\b",x)]
        result={"status":"ACB_CONFIG_POINTER_XREFS_COMPLETE","read_only":True,
                "library":MEMBER,"size":len(raw),"global_address":"0x4b500",
                "access_count":len(hits),"accesses":hits,"relevant_symbols":symbols,
                "limitations":"This static scan detects common ADRP + [base,#0x500] accesses. It does not prove runtime order or identify heap/object ownership."}
        OUT.parent.mkdir(parents=True,exist_ok=True)
        OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print("STATUS:",result["status"])
        print("GLOBAL:",result["global_address"],"ACCESS COUNT:",len(hits))
        print("\nRELEVANT SYMBOLS:")
        for x in symbols: print(x)
        for n,h in enumerate(hits,1):
            print(f"\n--- ACCESS {n} (adrp line {h['adrp_line']}, access line {h['access_line']}) ---")
            for x in h["context"]: print(x)
        print("\nREPORT:",OUT)
        print("Read-only; APK and game files unchanged.")
    finally: tmp.unlink(missing_ok=True)

if __name__=="__main__": main()
