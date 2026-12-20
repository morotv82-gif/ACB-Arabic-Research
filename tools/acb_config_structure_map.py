#!/usr/bin/env python3
"""Map config-structure field accesses in libhook_impl.so (read-only static audit)."""
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PKG="ch.plum.acbrecomp"
MEMBER="lib/arm64-v8a/libhook_impl.so"
OUT=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_config_structure_map.json"

def run(args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=120)
    return p.returncode,p.stdout,p.stderr

def main():
    rc,out,err=run(["cmd","package","path",PKG])
    apks=[x.split(":",1)[1].strip() for x in out.splitlines() if x.startswith("package:")]
    if not apks: raise RuntimeError("APK path unavailable: "+out+err)
    with zipfile.ZipFile(apks[0]) as z: raw=z.read(MEMBER)
    with tempfile.NamedTemporaryFile(prefix="acb_cfg_struct_",suffix=".so",delete=False) as f:
        f.write(raw); tmp=Path(f.name)
    try:
        rc,dis,derr=run(["llvm-objdump","-d",str(tmp)])
        if rc: raise RuntimeError(derr)
        lines=dis.splitlines()
        # Identify ADRP instructions resolving the config global page and track
        # register aliases through a small local window to memory operations.
        records=[]
        for i,line in enumerate(lines):
            m=re.search(r"^\s*([0-9a-f]+):.*\badrp\s+(x\d+),\s*0x4b000\b",line)
            if not m: continue
            addr=int(m.group(1),16); reg=m.group(2)
            window=lines[i:min(i+24,len(lines))]
            for j,x in enumerate(window[1:],1):
                # Find direct global slot accesses such as [xN,#0x500].
                mm=re.search(r"\b(ldr|str|ldur|stur)\s+(x\d+|w\d+),\s*\["+reg+r",\s*#(0x[0-9a-f]+|\d+)\]",x)
                if mm:
                    slot=int(mm.group(3),0)
                    field_access={"instruction":x.strip(),"global_slot_offset":slot,
                                  "global_slot_address":hex(0x4b000+slot),"operation":mm.group(1)}
                    if slot==0x500:
                        base_reg=mm.group(2)
                        # Follow field loads/stores from the loaded config pointer.
                        for k,y in enumerate(window[j+1:],j+1):
                            fm=re.search(r"\b(ldr|str|ldrb|strb|ldur|stur)\s+(x\d+|w\d+|q\d+),\s*\["+base_reg+r",\s*#(0x[0-9a-f]+|\d+)\]",y)
                            if fm:
                                field_access.setdefault("structure_fields",[]).append({
                                    "instruction":y.strip(),"offset":int(fm.group(3),0),
                                    "operation":fm.group(1),"register":fm.group(2)})
                    records.append({"adrp_address":hex(addr),"context":window[max(0,j-2):min(len(window),j+5)],
                                    "access":field_access})
        # Focused disassembly of init_hook_param, init_gsl, hook_fopen and allocation hook.
        names=["init_hook_param","init_gsl","hook_fopen","hook_gsl_memory_alloc_pure_64","hook_android_dlopen_ext"]
        rsy,syms,se=run(["llvm-readelf","-WsW",str(tmp)])
        symbols={}
        for line in syms.splitlines():
            for name in names:
                if re.search(r"\b"+re.escape(name)+r"$",line.strip()):
                    parts=line.split()
                    if len(parts)>=8:
                        try: symbols[name]={"address":int(parts[1],16),"size":int(parts[2]),"line":line.strip()}
                        except ValueError: pass
        function_context={}
        for name,info in symbols.items():
            start=info["address"]
            # Limit to symbol size; use bounded disassembly.
            stop=start+max(info["size"],4)
            rr,dd,de=run(["llvm-objdump","-d","--start-address="+hex(start),"--stop-address="+hex(stop),str(tmp)])
            function_context[name]=dd.splitlines()[-min(100,len(dd.splitlines())):]
        result={"status":"ACB_CONFIG_STRUCTURE_MAP_COMPLETE","read_only":True,
                "library":MEMBER,"size":len(raw),"global_config_slot":"0x4b500",
                "config_global_accesses":records,"functions":function_context,
                "limitations":"Static heuristic. Register tracking is local and incomplete; offsets are observed field accesses, not semantic field definitions. No runtime config values are read."}
        OUT.parent.mkdir(parents=True,exist_ok=True)
        OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print("STATUS:",result["status"])
        print("GLOBAL CONFIG SLOT: 0x4b500")
        print("ACCESS RECORDS:",len(records))
        for n,r in enumerate(records,1):
            print(f"\n--- GLOBAL ACCESS {n} @ {r['adrp_address']} ---")
            print("ACCESS:",r["access"])
            for x in r["context"]: print(x)
        print("\nFUNCTIONS:")
        for name,body in function_context.items():
            print(f"\n--- {name} ---")
            for x in body: print(x)
        print("\nREPORT:",OUT)
        print("Read-only; APK and game files unchanged.")
    finally: tmp.unlink(missing_ok=True)

if __name__=="__main__": main()
