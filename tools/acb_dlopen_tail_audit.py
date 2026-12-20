#!/usr/bin/env python3
"""Read-only focused tail audit of hook_android_dlopen_ext."""
from __future__ import annotations
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PACKAGE = "ch.plum.acbrecomp"
MEMBER = "lib/arm64-v8a/libhook_impl.so"
START = 0x1c600
STOP = 0x1c904  # hook_android_dlopen_ext starts at 0x1c4c8, size 1084 (0x43c)
OUT = Path.home() / "ACB_AR_WORK" / "extracted" / "acb_dlopen_tail_audit.json"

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
    with tempfile.NamedTemporaryFile(prefix="acb_dlopen_tail_", suffix=".so", delete=False) as f:
        f.write(raw)
        tmp = Path(f.name)
    try:
        dis = run(["llvm-objdump", "-d", f"--start-address=0x{START:x}",
                   f"--stop-address=0x{STOP:x}", str(tmp)])
        strings = run(["strings", "-a", "-t", "x", str(tmp)])
        dis_lines = []
        for line in dis["out"].splitlines():
            m = re.match(r"\\s*([0-9a-fA-F]+):", line)
            if m and START <= int(m.group(1), 16) < STOP:
                dis_lines.append(line)
        interesting = []
        for line in strings["out"].splitlines():
            m = re.match(r"\\s*([0-9a-fA-F]+)\\s+(.*)", line)
            if m:
                addr, value = int(m.group(1), 16), m.group(2)
                if 0x10d80 <= addr < 0x12900 and any(k in value.lower() for k in
                    ("hook", "gsl", "driver", "vulkan", "namespace", "patched", "fallback", "failed", "init_")):
                    interesting.append(line)
        obj = {
            "status": "ACB_DLOPEN_TAIL_AUDIT_COMPLETE" if dis["rc"] == 0 else "ACB_DLOPEN_TAIL_AUDIT_PARTIAL",
            "read_only": True, "library": MEMBER, "size": len(raw),
            "function_start": "0x1c4c8", "function_size": 1084,
            "disassembly_range": [hex(START), hex(STOP)],
            "disassembly": dis_lines, "related_strings": interesting,
            "errors": [x for x in (dis["err"], strings["err"]) if x]
        }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
        print("STATUS:", obj["status"])
        print("FUNCTION:", obj["function_start"], "size:", obj["function_size"])
        print("DISASSEMBLY RANGE:", hex(START), "-", hex(STOP))
        print("\\nRELATED STRINGS:")
        for line in interesting:
            print(line)
        print("\\nFOCUSED DISASSEMBLY:")
        for line in dis_lines:
            print(line)
        for err in obj["errors"]:
            print("ERROR:", err[-1500:])
        print("\\nREPORT:", OUT)
        print("Read-only; APK and game files unchanged.")
    finally:
        tmp.unlink(missing_ok=True)

if __name__ == "__main__":
    main()
