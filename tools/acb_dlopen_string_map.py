#!/usr/bin/env python3
"""Read-only map of string literals referenced by hook_android_dlopen_ext."""
from __future__ import annotations
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PACKAGE = "ch.plum.acbrecomp"
MEMBER = "lib/arm64-v8a/libhook_impl.so"
OUT = Path.home() / "ACB_AR_WORK" / "extracted" / "acb_dlopen_string_map.json"
RANGES = [
    (0x10d80, 0x10f10), (0x11600, 0x11680), (0x117a0, 0x11830),
    (0x11880, 0x11910), (0x11fa0, 0x12010), (0x12000, 0x120a0),
    (0x112d0, 0x11320), (0x12780, 0x12820),
]

def run(args, timeout=50):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return {"rc": p.returncode, "out": p.stdout, "err": p.stderr}
    except Exception as e:
        return {"rc": 999, "out": "", "err": str(e)}

def in_ranges(addr):
    return any(a <= addr < b for a,b in RANGES)

def main():
    p = run(["cmd", "package", "path", PACKAGE])
    paths = [x.split(":",1)[1].strip() for x in p["out"].splitlines() if x.startswith("package:")]
    if not paths: raise RuntimeError("Cannot resolve APK: " + p["out"] + p["err"])
    apk = Path(paths[0])
    with zipfile.ZipFile(apk) as z: raw = z.read(MEMBER)
    with tempfile.NamedTemporaryFile(prefix="acb_rodata_map_", suffix=".so", delete=False) as f:
        f.write(raw); tmp = Path(f.name)
    try:
        ro = run(["llvm-objdump", "-s", "--section=.rodata", str(tmp)])
        dis = run(["llvm-objdump", "-d", "--disassemble-symbols=hook_android_dlopen_ext", str(tmp)])
        st = run(["strings", "-a", "-t", "x", str(tmp)])
        ro_lines = []
        for line in ro["out"].splitlines():
            m = re.match(r"\s*([0-9a-fA-F]+)\s+", line)
            if m and in_ranges(int(m.group(1),16)):
                ro_lines.append(line)
        # Keep the latter half containing dlsym, namespace loading and hook application.
        dis_lines = []
        for line in dis["out"].splitlines():
            m = re.match(r"\s*([0-9a-fA-F]+):", line)
            if m and int(m.group(1),16) >= 0x1c5b0:
                dis_lines.append(line)
        str_lines = []
        for line in st["out"].splitlines():
            m = re.match(r"\s*([0-9a-fA-F]+)\s+(.*)", line)
            if m and in_ranges(int(m.group(1),16)):
                str_lines.append(line)
        obj = {
            "status": "ACB_DLOPEN_STRING_MAP_COMPLETE" if ro["rc"] == 0 and dis["rc"] == 0 else "ACB_DLOPEN_STRING_MAP_PARTIAL",
            "read_only": True, "library": MEMBER, "size": len(raw),
            "rodata_target_ranges": ro_lines, "strings_target_ranges": str_lines,
            "disassembly_from_1c5b0": dis_lines,
            "errors": [x for x in (ro["err"], dis["err"], st["err"]) if x]
        }
        OUT.parent.mkdir(parents=True,exist_ok=True)
        OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        print("STATUS:",obj["status"])
        print("\nTARGETED RODATA BYTES:")
        for x in ro_lines: print(x)
        print("\nTARGETED STRINGS:")
        for x in str_lines: print(x)
        print("\nDISASSEMBLY FROM 0x1c5b0:")
        for x in dis_lines: print(x)
        for e in obj["errors"]: print("ERROR:",e[-1200:])
        print("\nREPORT:",OUT)
        print("Read-only; APK and game files unchanged.")
    finally:
        tmp.unlink(missing_ok=True)

if __name__ == "__main__":
    main()
