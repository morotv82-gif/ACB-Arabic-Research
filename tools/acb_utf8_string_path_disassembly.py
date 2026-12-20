#!/usr/bin/env python3
"""Read-only disassembly of game-owned UTF-8 string helpers in ACB Recomp."""
from __future__ import annotations
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

APK = "/data/app/~~mCowbp0s9rYS14EgekXeXw==/ch.plum.acbrecomp-1DHJO9DGHoAp_MGVZn7JrQ==/base.apk"
LIB = "lib/arm64-v8a/libacbrecomp.so"
SYMBOLS = ["tm_gwstrdup_utf8", "tm_utf8_to_utf16", "tm_u2w"]

def main():
    out = Path.home() / "ACB_AR_WORK" / "extracted" / "acb_utf8_string_path_disassembly.json"
    with zipfile.ZipFile(APK) as z:
        data = z.read(LIB)
    with tempfile.NamedTemporaryFile(prefix="acb_elf_", suffix=".so") as f:
        f.write(data)
        f.flush()
        cmd = ["llvm-objdump", "-d", "--demangle",
               "--disassemble-symbols=" + ",".join(SYMBOLS), f.name]
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, errors="replace", timeout=180)
    funcs, current = {}, None
    for line in p.stdout.splitlines():
        m = re.match(r"^[0-9a-fA-F]+ <(.+)>:$", line.strip())
        if m:
            current = m.group(1)
            funcs[current] = []
        elif current and line.strip():
            funcs[current].append(line.rstrip())
    calls = {name: [x for x in lines if re.search(r"\\b(bl|blr)\\b", x)]
             for name, lines in funcs.items()}
    report = {
        "status": "ACB_UTF8_STRING_PATH_DISASSEMBLY_COMPLETE" if p.returncode == 0 else "ACB_UTF8_STRING_PATH_DISASSEMBLY_FAILED",
        "read_only": True, "apk_members_written": False, "library": LIB,
        "library_bytes": len(data), "symbols_requested": SYMBOLS,
        "returncode": p.returncode, "stderr": p.stderr[:4000],
        "functions_found": list(funcs),
        "functions": {k: v[:500] for k, v in funcs.items()},
        "call_instruction_counts": {k: len(v) for k, v in calls.items()},
        "call_instructions": {k: v[:100] for k, v in calls.items()},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
    print("STATUS:", report["status"], "| return code:", p.returncode,
          "| functions found:", len(funcs), "| library bytes:", len(data))
    for name, lines in funcs.items():
        print("\\nFUNCTION:", name, "| disassembly lines:", len(lines),
              "| calls:", len(calls[name]))
        for line in lines[:45]:
            print(line)
        if len(lines) > 45:
            print("... remaining instructions saved in JSON report")
    if p.stderr.strip():
        print("\\nSTDERR:", p.stderr[:2000])
    print("\\nReport:", out)
    print("Temporary ELF copy removed; APK and game files were not modified.")

if __name__ == "__main__":
    main()
