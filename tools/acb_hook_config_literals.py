#!/usr/bin/env python3
"""Extract relevant ASCII literals and exact address mappings from libhook_impl.so."""
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PKG = "ch.plum.acbrecomp"
MEMBER = "lib/arm64-v8a/libhook_impl.so"
OUT = Path.home() / "ACB_AR_WORK" / "extracted" / "acb_hook_config_literals.json"
NEEDLES = ("hook", "init", "gsl", "fopen", "redirect", ".so", "patched", "namespace", "driver", "path", "/")

def run(args):
    p = subprocess.run(args, capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout, p.stderr

def main():
    rc, out, err = run(["cmd", "package", "path", PKG])
    apks = [x.split(":",1)[1].strip() for x in out.splitlines() if x.startswith("package:")]
    if not apks: raise RuntimeError("APK path unavailable: " + out + err)
    with zipfile.ZipFile(apks[0]) as z: data = z.read(MEMBER)
    with tempfile.NamedTemporaryFile(prefix="acb_hook_literals_", suffix=".so", delete=False) as f:
        f.write(data); tmp = Path(f.name)
    try:
        rc, strings, serr = run(["strings", "-a", "-t", "x", str(tmp)])
        if rc: raise RuntimeError(serr)
        found = []
        for line in strings.splitlines():
            m = re.match(r"\s*([0-9a-fA-F]+)\s+(.*)", line)
            if not m: continue
            s = m.group(2)
            if any(n in s.lower() for n in NEEDLES):
                found.append({"offset": int(m.group(1),16), "hex_offset":m.group(1), "text":s})
        # Exact literals referenced by ADR/ADRP+ADD in the audited function.
        refs = [0x11620,0x127c0,0x124b7,0x11fb4,0x11897,0x11e1d,0x12934,0x10fca,0x10d98,0x1210c,0x11e32,0x117c1]
        by = {x["offset"]:x["text"] for x in found}
        result = {
            "status":"ACB_HOOK_CONFIG_LITERALS_COMPLETE",
            "read_only":True,"library":MEMBER,"size":len(data),
            "referenced_addresses":[{"address":hex(a),"literal":by.get(a,"not matched by filtered strings")} for a in refs],
            "relevant_strings":found,
            "note":"String offsets are file offsets in ELF; they are not runtime config values."
        }
        OUT.parent.mkdir(parents=True,exist_ok=True)
        OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print("STATUS:",result["status"])
        print("\nREFERENCED ADDRESSES:")
        for x in result["referenced_addresses"]: print(x["address"],"->",x["literal"])
        print("\nRELEVANT STRINGS:")
        for x in found: print(x["hex_offset"],x["text"])
        print("\nREPORT:",OUT)
        print("Read-only; APK and game files unchanged.")
    finally:
        tmp.unlink(missing_ok=True)

if __name__ == "__main__": main()
