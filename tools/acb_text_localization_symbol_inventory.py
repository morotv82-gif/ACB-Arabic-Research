#!/usr/bin/env python3
"""Read-only inventory of likely game text/localization/font symbols in ACB Recomp."""
from __future__ import annotations
import json, re, shutil, subprocess, tempfile, zipfile
from pathlib import Path

APK = "/data/app/~~mCowbp0s9rYS14EgekXeXw==/ch.plum.acbrecomp-1DHJO9DGHoAp_MGVZn7JrQ==/base.apk"
LIB = "lib/arm64-v8a/libacbrecomp.so"
TOKENS = re.compile(
    r"locali[sz]|subtitle|dialog|caption|font|glyph|text|utf8|utf16|"
    r"unicode|bidi|shape|render.*string|string.*render|draw.*string|"
    r"string.*draw|locres|locstr|language|conversation|hud",
    re.I,
)
NOISE = re.compile(r"std::|__ndk1|codecvt|basic_string|char_traits|allocator|"
                   r"type_info|typeinfo|vtable for|non-virtual thunk", re.I)

def main():
    out = Path.home() / "ACB_AR_WORK" / "extracted" / "acb_text_localization_symbol_inventory.json"
    with zipfile.ZipFile(APK) as z:
        data = z.read(LIB)
    with tempfile.NamedTemporaryFile(prefix="acb_symbols_", suffix=".so") as f:
        f.write(data)
        f.flush()
        p = subprocess.run(["llvm-readelf", "-Ws", f.name], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True, errors="replace", timeout=180)
    raw = []
    for line in p.stdout.splitlines():
        m = re.match(r"\s*\d+:\s+([0-9a-fA-F]+)\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(.+)$", line)
        if not m:
            continue
        value, size, typ, bind, vis, ndx, name = m.groups()
        if TOKENS.search(name) and not NOISE.search(name):
            raw.append({"value": value, "size": int(size), "type": typ,
                        "bind": bind, "visibility": vis, "section": ndx,
                        "mangled": name.strip()})
    names = [x["mangled"] for x in raw]
    demangled = []
    cxx = shutil.which("llvm-cxxfilt") or shutil.which("c++filt")
    if cxx and names:
        q = subprocess.run([cxx], input="\n".join(names)+"\n", stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True, errors="replace", timeout=60)
        demangled = q.stdout.splitlines()
    for i, item in enumerate(raw):
        item["demangled"] = demangled[i] if i < len(demangled) else item["mangled"]
    # Deduplicate identical symbol rows while preserving first occurrence.
    seen, rows = set(), []
    for x in raw:
        key = (x["value"], x["mangled"], x["section"])
        if key not in seen:
            seen.add(key)
            rows.append(x)
    report = {
        "status": "ACB_TEXT_LOCALIZATION_SYMBOL_INVENTORY_COMPLETE" if p.returncode == 0 else "ACB_TEXT_LOCALIZATION_SYMBOL_INVENTORY_FAILED",
        "read_only": True, "apk_members_written": False, "library": LIB,
        "library_bytes": len(data), "readelf_returncode": p.returncode,
        "readelf_stderr": p.stderr[:3000], "demangler": cxx,
        "candidate_count": len(rows), "candidates": rows[:500],
        "limitations": ["Symbol names are clues, not proof of runtime call paths.",
                        "Static, stripped, or custom code may have no descriptive symbol names.",
                        "DXVK HUD symbols are not assumed to be game UI text."],
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("STATUS:", report["status"], "| candidates:", len(rows),
          "| demangler:", cxx or "unavailable", "| ELF bytes:", len(data))
    for x in rows[:180]:
        print(f'{x["section"]:>4} {x["type"]:<5} {x["size"]:>7} {x["value"]}  {x["demangled"][:240]}')
    if len(rows) > 180:
        print("... remaining candidates saved in JSON report")
    if p.stderr.strip():
        print("STDERR:", p.stderr[:1500])
    print("Report:", out)
    print("Temporary ELF copy removed; APK and game files were not modified.")

if __name__ == "__main__":
    main()
