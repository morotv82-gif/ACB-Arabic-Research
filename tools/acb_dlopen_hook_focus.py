#!/usr/bin/env python3
"""Read-only focused audit of hook_android_dlopen_ext and dynamic hook setup."""
from __future__ import annotations
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PACKAGE = "ch.plum.acbrecomp"
MEMBER = "lib/arm64-v8a/libhook_impl.so"
OUT = Path.home() / "ACB_AR_WORK" / "extracted" / "acb_dlopen_hook_focus.json"
SYMBOL = "hook_android_dlopen_ext"

def run(args, timeout=50):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return {"rc": p.returncode, "out": p.stdout, "err": p.stderr}
    except Exception as e:
        return {"rc": 999, "out": "", "err": str(e)}

def main():
    p = run(["cmd", "package", "path", PACKAGE])
    apk_paths = [x.split(":", 1)[1].strip() for x in p["out"].splitlines() if x.startswith("package:")]
    if not apk_paths:
        raise RuntimeError("Cannot resolve target APK: " + p["out"] + p["err"])
    apk = Path(apk_paths[0])
    with zipfile.ZipFile(apk) as z:
        raw = z.read(MEMBER)
    with tempfile.NamedTemporaryFile(prefix="acb_dlopen_focus_", suffix=".so", delete=False) as f:
        f.write(raw)
        tmp = Path(f.name)
    try:
        sy = run(["llvm-readelf", "-WsW", str(tmp)])
        rel = run(["llvm-readelf", "-rW", str(tmp)])
        dyn = run(["llvm-readelf", "-dW", str(tmp)])
        # Termux llvm-objdump supports symbol-scoped disassembly on the installed toolchain.
        dis = run(["llvm-objdump", "-d", "--disassemble-symbols=" + SYMBOL, str(tmp)])
        strings = run(["strings", "-a", "-t", "x", str(tmp)])
        wanted = re.compile(r"dlsym|dlopen|android_dlopen_ext|hook|redirect|fopen|init_hook_param|namespace|symbol|failed|applied|load", re.I)
        string_hits = [x.strip() for x in strings["out"].splitlines() if wanted.search(x)]
        symbol_hits = [x.strip() for x in sy["out"].splitlines() if wanted.search(x)]
        reloc_hits = [x.strip() for x in rel["out"].splitlines() if wanted.search(x)]
        dyn_hits = [x.strip() for x in dyn["out"].splitlines() if wanted.search(x)]
        obj = {
            "status": "ACB_DLOPEN_HOOK_FOCUS_COMPLETE" if dis["rc"] == 0 else "ACB_DLOPEN_HOOK_FOCUS_PARTIAL",
            "read_only": True, "package": PACKAGE, "apk": str(apk),
            "library": MEMBER, "size": len(raw),
            "disassembly_returncode": dis["rc"], "disassembly": dis["out"],
            "symbols": symbol_hits[:160], "relocations": reloc_hits[:160],
            "dynamic_section": dyn_hits[:100], "strings": string_hits[:160],
            "errors": {k:v["err"][-1600:] for k,v in (("symbols",sy),("relocations",rel),("dynamic",dyn),("disassembly",dis),("strings",strings)) if v["rc"] != 0}
        }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("STATUS:", obj["status"])
        print("LIBRARY SIZE:", len(raw))
        print("\nSYMBOLS:")
        for x in obj["symbols"]: print(x)
        print("\nRELOCATIONS:")
        for x in obj["relocations"]: print(x)
        print("\nDYNAMIC SECTION:")
        for x in obj["dynamic_section"]: print(x)
        print("\nFOCUSED DISASSEMBLY:")
        print(obj["disassembly"])
        print("\nRELEVANT STRINGS:")
        for x in obj["strings"]: print(x)
        for k,v in obj["errors"].items(): print("ERROR", k, v)
        print("\nREPORT:", OUT)
        print("Read-only; APK and game files unchanged.")
    finally:
        tmp.unlink(missing_ok=True)

if __name__ == "__main__":
    main()
