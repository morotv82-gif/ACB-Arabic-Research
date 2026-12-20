#!/usr/bin/env python3
"""Read-only PLT/GOT disassembly audit for ACB Recomp UTF helpers."""
from __future__ import annotations
import shutil, subprocess, tempfile, zipfile
from pathlib import Path

APK = "/data/app/~~mCowbp0s9rYS14EgekXeXw==/ch.plum.acbrecomp-1DHJO9DGHoAp_MGVZn7JrQ==/base.apk"
LIB = "lib/arm64-v8a/libacbrecomp.so"
TARGETS = ("tm_gwstrdup_utf8", "tm_u2w", "tm_utf8_to_utf16")

def run(args):
    p = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return p.returncode, p.stdout

def main():
    objdump = shutil.which("llvm-objdump") or shutil.which("objdump")
    readelf = shutil.which("llvm-readelf") or shutil.which("readelf")
    if not objdump or not readelf:
        raise RuntimeError("Need llvm-objdump/objdump and llvm-readelf/readelf on PATH")
    with zipfile.ZipFile(APK) as z:
        raw = z.read(LIB)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(prefix="acb_plt_", suffix=".so", delete=False) as f:
            f.write(raw)
            tmp_path = f.name
        rc1, dis = run([objdump, "-d", "--section=.plt", tmp_path])
        rc2, rel = run([readelf, "-rW", tmp_path])
        rc3, syms = run([readelf, "-sW", tmp_path])
        if rc1 or rc2 or rc3:
            raise RuntimeError(f"tool failure: objdump={rc1}, reloc={rc2}, symbols={rc3}")
        lines = dis.splitlines()
        # Keep the complete PLT listing if modest; otherwise retain context around target-related
        # relocation symbol names from readelf plus the PLT listing for manual correlation.
        print("STATUS: ACB_PLT_GOT_AUDIT_COMPLETE")
        print("Library bytes:", len(raw))
        print("\n=== Target symbol table entries ===")
        for line in syms.splitlines():
            if any(t in line for t in TARGETS):
                print(line)
        print("\n=== Target relocation entries ===")
        for line in rel.splitlines():
            if any(t in line for t in TARGETS):
                print(line)
        print("\n=== .plt disassembly ===")
        print(dis if len(dis) < 120000 else "\n".join(lines[:1200]) + "\n[truncated after 1200 lines]")
        print("\nTemporary ELF was removed; APK and game files were not modified.")
    finally:
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)

if __name__ == "__main__":
    main()
