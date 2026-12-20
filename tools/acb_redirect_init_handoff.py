#!/usr/bin/env python3
"""Read-only audit of who supplies init_hook_param and how the redirect hook is initialized."""
from __future__ import annotations
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PACKAGE = "ch.plum.acbrecomp"
APK_LIB = "lib/arm64-v8a/"
TARGETS = ("libfile_redirect_hook.so", "libhook_impl.so", "libmain_hook.so")
OUT = Path.home() / "ACB_AR_WORK" / "extracted" / "acb_redirect_init_handoff.json"

def run(args, timeout=35):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return {"rc": p.returncode, "out": p.stdout, "err": p.stderr}
    except Exception as e:
        return {"rc": 999, "out": "", "err": str(e)}

def inspect(name, raw):
    tmp = None
    with tempfile.NamedTemporaryFile(prefix="acb_handoff_", suffix=".so", delete=False) as f:
        f.write(raw)
        tmp = Path(f.name)
    try:
        sy = run(["llvm-readelf", "-WsW", str(tmp)])
        rel = run(["llvm-readelf", "-rW", str(tmp)])
        # Full disassembly is limited to the small hook libraries, never the 418 MB game library.
        dis = run(["llvm-objdump", "-d", str(tmp)], timeout=50) if name in TARGETS else {"rc": 0, "out": "", "err": ""}
        sym_lines = [x.strip() for x in sy["out"].splitlines()
                     if re.search(r"init_hook_param|hook_android_dlopen_ext|hook_fopen|file_redirect|param", x, re.I)]
        rel_lines = [x.strip() for x in rel["out"].splitlines()
                     if re.search(r"init_hook_param|hook_android_dlopen_ext|hook_fopen|fopen|param", x, re.I)]
        # Keep only callsite neighborhoods that mention the init function or its PLT label.
        lines = dis["out"].splitlines()
        call_hits = []
        for i, line in enumerate(lines):
            if re.search(r"init_hook_param(@plt)?", line, re.I):
                call_hits.extend(lines[max(0, i-10):min(len(lines), i+5)])
        return {
            "name": name, "size": len(raw),
            "symbols": sym_lines[:120], "relocations": rel_lines[:120],
            "init_callsite_context": call_hits[:160],
            "disassembly_status": dis["rc"],
            "errors": [x for x in (sy["err"], rel["err"], dis["err"]) if x]
        }
    finally:
        tmp.unlink(missing_ok=True)

def main():
    p = run(["cmd", "package", "path", PACKAGE])
    apk_paths = [x.split(":", 1)[1].strip() for x in p["out"].splitlines() if x.startswith("package:")]
    if not apk_paths:
        raise RuntimeError("Cannot resolve target APK: " + p["out"] + p["err"])
    apk = Path(apk_paths[0])
    with zipfile.ZipFile(apk) as z:
        names = set(z.namelist())
        results = []
        for lib in TARGETS:
            member = APK_LIB + lib
            if member in names:
                results.append(inspect(lib, z.read(member)))
        # Inventory any other APK library that imports or relocates init_hook_param.
        extra = []
        skipped_large = []
        for member in sorted(n for n in names if n.startswith(APK_LIB) and n.endswith(".so") and n not in {APK_LIB+x for x in TARGETS}):
            info = z.getinfo(member)
            # Avoid loading the very large game library into Termux RAM.
            if info.file_size > 16 * 1024 * 1024:
                skipped_large.append({"name": member, "uncompressed_size": info.file_size})
                continue
            raw = z.read(member)
            with tempfile.NamedTemporaryFile(prefix="acb_symscan_", suffix=".so", delete=False) as f:
                f.write(raw); t = Path(f.name)
            try:
                sy = run(["llvm-readelf", "-WsW", str(t)])
                rel = run(["llvm-readelf", "-rW", str(t)])
                matches = [x.strip() for x in (sy["out"] + "\n" + rel["out"]).splitlines()
                           if "init_hook_param" in x or "hook_fopen" in x]
                if matches:
                    extra.append({"name": member, "matches": matches[:30]})
            finally:
                t.unlink(missing_ok=True)
    obj = {
        "status": "ACB_REDIRECT_INIT_HANDOFF_AUDIT_COMPLETE",
        "read_only": True, "package": PACKAGE, "apk": str(apk),
        "libraries": results, "other_libraries_referencing_init": extra, "skipped_large_libraries": skipped_large,
        "limitations": [
            "Static ELF references do not prove the hook successfully initializes at runtime.",
            "No runtime configuration values are read or changed.",
            "No APK or game files are modified."
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", obj["status"])
    for x in results:
        print("\n==========", x["name"], "==========")
        print("SIZE:", x["size"])
        print("SYMBOLS:")
        for s in x["symbols"]: print(s)
        print("RELOCATIONS:")
        for s in x["relocations"]: print(s)
        print("INIT CALLSITE CONTEXT:")
        for s in x["init_callsite_context"]: print(s)
        for e in x["errors"]: print("ERROR:", e[-1000:])
    print("\nOTHER LIBRARIES REFERENCING INIT:")
    print(json.dumps(extra, ensure_ascii=False, indent=2))
    print("\nREPORT:", OUT)
    print("Read-only; APK and game files unchanged.")

if __name__ == "__main__":
    main()
