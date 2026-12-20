#!/usr/bin/env python3
"""Read-only audit of property/config-origin clues in libhook_impl.so."""
from __future__ import annotations
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PACKAGE = "ch.plum.acbrecomp"
MEMBER = "lib/arm64-v8a/libhook_impl.so"
OUT = Path.home() / "ACB_AR_WORK" / "extracted" / "acb_redirect_property_config_audit.json"

def run(args, timeout=60):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return {"rc": p.returncode, "out": p.stdout, "err": p.stderr}
    except Exception as e:
        return {"rc": 999, "out": "", "err": str(e)}

def main():
    p = run(["cmd", "package", "path", PACKAGE])
    paths = [x.split(":", 1)[1].strip() for x in p["out"].splitlines() if x.startswith("package:")]
    if not paths:
        raise RuntimeError("Cannot resolve APK: " + p["out"] + p["err"])
    apk = Path(paths[0])
    with zipfile.ZipFile(apk) as z:
        raw = z.read(MEMBER)
    with tempfile.NamedTemporaryFile(prefix="acb_prop_cfg_", suffix=".so", delete=False) as f:
        f.write(raw)
        tmp = Path(f.name)
    try:
        sym = run(["llvm-readelf", "-WsW", str(tmp)])
        rel = run(["llvm-readelf", "-rW", str(tmp)])
        strings = run(["strings", "-a", "-t", "x", str(tmp)])
        hook = run(["llvm-objdump", "-d", "--disassemble-symbols=hook_android_dlopen_ext", str(tmp)])
        fopen = run(["llvm-objdump", "-d", "--disassemble-symbols=hook_fopen", str(tmp)])
        init = run(["llvm-objdump", "-d", "--disassemble-symbols=init_hook_param", str(tmp)])
        key = re.compile(r"system_property|property_get|persist\.|debug\.|redirect|overlay|prefix|storage|sdcard|/data/|/storage/|/sdcard/|/mnt/|config|hook_fopen|init_hook_param", re.I)
        str_hits = [x.strip() for x in strings["out"].splitlines() if key.search(x)]
        sym_hits = [x.strip() for x in sym["out"].splitlines() if key.search(x)]
        rel_hits = [x.strip() for x in rel["out"].splitlines() if key.search(x)]
        obj = {
            "status": "ACB_REDIRECT_PROPERTY_CONFIG_AUDIT_COMPLETE" if all(x["rc"] == 0 for x in (sym,rel,strings,hook,fopen,init)) else "ACB_REDIRECT_PROPERTY_CONFIG_AUDIT_PARTIAL",
            "read_only": True, "package": PACKAGE, "apk": str(apk), "library": MEMBER, "size": len(raw),
            "symbols": sym_hits, "relocations": rel_hits, "strings": str_hits,
            "hook_android_dlopen_ext_disassembly": hook["out"],
            "hook_fopen_disassembly": fopen["out"],
            "init_hook_param_disassembly": init["out"],
            "errors": {n:x["err"][-1800:] for n,x in (("symbols",sym),("relocations",rel),("strings",strings),("dlopen",hook),("fopen",fopen),("init",init)) if x["rc"] != 0},
            "limitations": [
                "Static disassembly and printable strings only; no runtime memory inspection.",
                "A property API import does not prove that it supplies the redirect path.",
                "No APK or game resource is modified."
            ]
        }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("STATUS:", obj["status"])
        print("LIBRARY SIZE:", len(raw))
        print("\nPROPERTY / CONFIG SYMBOLS:")
        for x in sym_hits: print(x)
        print("\nPROPERTY / CONFIG RELOCATIONS:")
        for x in rel_hits: print(x)
        print("\nPROPERTY / CONFIG STRINGS:")
        for x in str_hits: print(x)
        print("\nHOOK_ANDROID_DLOPEN_EXT:")
        print(hook["out"])
        print("\nHOOK_FOPEN:")
        print(fopen["out"])
        print("\nINIT_HOOK_PARAM:")
        print(init["out"])
        for n,x in obj["errors"].items(): print("ERROR", n, x)
        print("\nREPORT:", OUT)
        print("Read-only; APK and game files unchanged.")
    finally:
        tmp.unlink(missing_ok=True)

if __name__ == "__main__":
    main()
