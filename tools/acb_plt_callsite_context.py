#!/usr/bin/env python3
"""Bounded AArch64 disassembly around known helper PLT callsites (Termux-safe)."""
from __future__ import annotations
import bisect, json, re, subprocess, tempfile, zipfile
from pathlib import Path

APK = "/data/app/~~mCowbp0s9rYS14EgekXeXw==/ch.plum.acbrecomp-1DHJO9DGHoAp_MGVZn7JrQ==/base.apk"
LIB = "lib/arm64-v8a/libacbrecomp.so"
TARGETS = {
    "tm_gwstrdup_utf8": (0x1885E0A0, [0x1865C07C,0x1866E6A0,0x186837B8,0x18683860,0x186838AC]),
    "tm_u2w": (0x1885E0E0, [0x1865C504,0x1865F2B8,0x1866498C,0x1866499C,0x186654E0,0x186717C0,0x1867193C,0x18671AD4,0x18671B68,0x186753E8,0x186765EC,0x18676704,0x18679868,0x1867A2DC,0x1867A62C,0x1867A8F4,0x1867B2A8,0x18683284,0x18683328,0x1868333C,0x18683360]),
    "tm_utf8_to_utf16": (0x1885E4E0, [0x18664224,0x1866A78C,0x186716B8,0x186740E4,0x186742E4]),
}
LINE=re.compile(r"^\s*([0-9a-fA-F]+):\s*(.*)$")
LABEL=re.compile(r"^\s*([0-9a-fA-F]+) <(.+)>:$")
SYM=re.compile(r"^\s*\d+:\s+[0-9a-fA-F]+\s+(\d+)\s+FUNC\s+\S+\s+\S+\s+([0-9a-fA-F]+)\s+(.+?)\s*$")

def main():
    with zipfile.ZipFile(APK) as z:
        blob=z.read(LIB)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(prefix="acb_plt_ctx_",suffix=".so",delete=False) as f:
            f.write(blob); tmp=Path(f.name)

        # Restrict objdump to a compact window containing all 31 callsites.
        all_calls=sorted(a for _,calls in TARGETS.values() for a in calls)
        start=max(0,min(all_calls)-0x1000)
        stop=max(all_calls)+0x1000
        cmd=["llvm-objdump","-d","--no-show-raw-insn",
             f"--start-address=0x{start:x}",f"--stop-address=0x{stop:x}",str(tmp)]
        p=subprocess.run(cmd,capture_output=True,text=True)
        if p.returncode:
            raise RuntimeError("bounded llvm-objdump failed: "+p.stderr[-1500:])

        instructions=[]; labels=[]
        for line in p.stdout.splitlines():
            m=LABEL.match(line)
            if m:
                labels.append((int(m.group(1),16),m.group(2)))
                continue
            m=LINE.match(line)
            if m:
                instructions.append((int(m.group(1),16),m.group(2).strip()))
        instructions.sort()
        addrs=[x[0] for x in instructions]

        # Read ELF function symbols separately; include zero-sized symbols.
        q=subprocess.run(["llvm-readelf","--symbols","--wide",str(tmp)],
                         capture_output=True,text=True)
        symbols=[]
        if q.returncode==0:
            for line in q.stdout.splitlines():
                m=SYM.match(line)
                if m:
                    symbols.append((int(m.group(2),16),m.group(3).strip(),int(m.group(1))))
        symbols.sort()

        report={"status":"ACB_PLT_CALLSITE_CONTEXT_COMPLETE","read_only":True,
                "bounded_disassembly":True,"disassembly_range":[hex(start),hex(stop)],
                "disassembly_instruction_count":len(instructions),
                "objdump_labels":len(labels),"function_symbols":len(symbols),
                "targets":{}}
        for name,(plt,calls) in TARGETS.items():
            entries=[]
            for addr in calls:
                idx=bisect.bisect_left(addrs,addr)
                if idx>=len(addrs) or addrs[idx]!=addr:
                    entries.append({"call_site":hex(addr),"error":"callsite not present in bounded disassembly"})
                    continue
                prior=[x for x in labels if x[0]<=addr]
                label=max(prior,key=lambda x:x[0]) if prior else None
                prior_sym=[x for x in symbols if x[0]<=addr]
                sym=max(prior_sym,key=lambda x:x[0]) if prior_sym else None
                lo=max(0,idx-12); hi=min(len(instructions),idx+13)
                entries.append({
                    "call_site":hex(addr),
                    "nearest_objdump_label":({"address":hex(label[0]),"name":label[1]} if label else None),
                    "nearest_preceding_func_symbol":({"address":hex(sym[0]),"name":sym[1],"size":sym[2]} if sym else None),
                    "instructions":[{"address":hex(a),"text":t,"is_callsite":a==addr} for a,t in instructions[lo:hi]]
                })
            report["targets"][name]={"plt":hex(plt),"callsite_count":len(calls),"contexts":entries}

        out=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_plt_callsite_context.json"
        out.parent.mkdir(parents=True,exist_ok=True)
        out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print("STATUS:",report["status"],"| bounded range:",hex(start),"-",hex(stop))
        print("Disassembly instructions:",len(instructions),"| objdump labels:",len(labels),"| FUNC symbols:",len(symbols))
        for name,item in report["targets"].items():
            print("\nTARGET:",name,"| callsites:",item["callsite_count"])
            for c in item["contexts"]:
                print("\nCALLSITE:",c["call_site"])
                print("NEAREST FUNC:",c.get("nearest_preceding_func_symbol"))
                print("NEAREST LABEL:",c.get("nearest_objdump_label"))
                if "error" in c:
                    print("ERROR:",c["error"])
                for ins in c.get("instructions",[]):
                    print(">>" if ins["is_callsite"] else "  ",ins["address"],ins["text"])
        print("\nReport:",out)
        print("APK and game files were not modified.")
    finally:
        if tmp and tmp.exists():
            tmp.unlink()

if __name__=="__main__":
    main()
