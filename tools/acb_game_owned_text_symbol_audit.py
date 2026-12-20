#!/usr/bin/env python3
"""Narrow game-owned text/localization symbol search; excludes DXVK and C++ noise."""
from __future__ import annotations
import json, re, shutil, subprocess, tempfile, zipfile
from pathlib import Path

APK = "/data/app/~~mCowbp0s9rYS14EgekXeXw==/ch.plum.acbrecomp-1DHJO9DGHoAp_MGVZn7JrQ==/base.apk"
LIB = "lib/arm64-v8a/libacbrecomp.so"
TERMS = re.compile(
    r"(^|[^a-z0-9])(?:tm_[a-z0-9_]*(?:text|string|utf|wide|local|lang|font|glyph|char|unicode)[a-z0-9_]*|"
    r"[a-z0-9_]*(?:localization|localized|subtitle|dialogue|caption|fontface|glyphrun|"
    r"bidi|shaping|textlayout|drawtext|gettext|loadstring|findstring|stringtable|"
    r"language|utf8|utf16|unicode)[a-z0-9_]*)(?=$|[^a-z0-9])",
    re.I,
)
NOISE = re.compile(
    r"^(?:dxvk::|std::|__ndk1::)|(?:typeinfo|vtable|typeinfo name for)|"
    r"(?:texture|textur|context|pipeline|shader|descriptor|allocator|char_traits)",
    re.I,
)

def main():
    out = Path.home() / "ACB_AR_WORK" / "extracted" / "acb_game_owned_text_symbol_audit.json"
    with zipfile.ZipFile(APK) as z:
        data = z.read(LIB)
    with tempfile.NamedTemporaryFile(prefix="acb_game_symbols_", suffix=".so") as f:
        f.write(data)
        f.flush()
        p = subprocess.run(["llvm-readelf", "-Ws", f.name], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True, errors="replace", timeout=180)
    rows, seen = [], set()
    for line in p.stdout.splitlines():
        m = re.match(r"\s*\d+:\s+([0-9a-fA-F]+)\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(.+)$", line)
        if not m:
            continue
        value, size, typ, bind, vis, ndx, name = m.groups()
        name = name.strip()
        if not TERMS.search(name) or NOISE.search(name):
            continue
        key = (value, name, ndx)
        if key in seen:
            continue
        seen.add(key)
        rows.append({"address": value, "size": int(size), "type": typ,
                     "binding": bind, "visibility": vis, "section": ndx,
                     "mangled": name})
    names = [x["mangled"] for x in rows]
    demangler = shutil.which("llvm-cxxfilt") or shutil.which("c++filt")
    if names and demangler:
        q = subprocess.run([demangler], input="\n".join(names)+"\n",
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, errors="replace", timeout=60)
        demangled = q.stdout.splitlines()
        for i, row in enumerate(rows):
            row["demangled"] = demangled[i] if i < len(demangled) else row["mangled"]
    else:
        for row in rows:
            row["demangled"] = row["mangled"]
    report = {
        "status": "ACB_GAME_OWNED_TEXT_SYMBOL_AUDIT_COMPLETE" if p.returncode == 0 else "ACB_GAME_OWNED_TEXT_SYMBOL_AUDIT_FAILED",
        "read_only": True, "apk_members_written": False, "library": LIB,
        "library_bytes": len(data), "readelf_returncode": p.returncode,
        "demangler": demangler, "candidate_count": len(rows), "candidates": rows[:500],
        "limitations": ["Name-based filtering only; absence is not proof of absent functionality.",
                        "A symbol name does not prove that the function is used by the game's text path.",
                        "Custom or stripped code may not expose descriptive names."],
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("STATUS:", report["status"], "| game-owned candidates:", len(rows),
          "| demangler:", demangler or "unavailable")
    for row in rows[:200]:
        print(f'{row["section"]:>4} {row["type"]:<5} {row["size"]:>7} {row["address"]}  {row["demangled"][:260]}')
    if len(rows) > 200:
        print("... remaining candidates saved in JSON report")
    if p.stderr.strip():
        print("STDERR:", p.stderr[:1500])
    print("Report:", out)
    print("Temporary ELF copy removed; APK and game files were not modified.")

if __name__ == "__main__":
    main()
