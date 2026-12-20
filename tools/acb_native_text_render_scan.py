#!/usr/bin/env python3
"""Read-only scan of ELF metadata and strings inside the ACB Recomp APK."""
from __future__ import annotations
import json, re, zipfile, subprocess
from pathlib import Path

APK = "/data/app/~~mCowbp0s9rYS14EgekXeXw==/ch.plum.acbrecomp-1DHJO9DGHoAp_MGVZn7JrQ==/base.apk"
OUT = Path.home() / "ACB_AR_WORK" / "extracted" / "acb_native_text_render_scan.json"
TARGETS = [
    "lib/arm64-v8a/libacbrecomp.so",
    "lib/arm64-v8a/libfile_redirect_hook.so",
    "lib/arm64-v8a/libmain_hook.so",
    "lib/arm64-v8a/libhook_impl.so",
]
PATTERNS = [
    r"harfbuzz|hb_shape|hb_buffer|hb_font", r"freetype|FT_Init_FreeType|FT_Load_Glyph",
    r"icu|ubidi|ubrk|ushape|u_shape", r"fribidi|bidi|bidirectional",
    r"fontconfig|font_manager|fontmanager", r"freetype", r"font|glyph|shap(e|ing)|text|unicode|utf.?8",
    r"vulkan|opengl|gles|shader|render"
]

def printable_strings(data):
    return [m.group().decode("latin1", "replace") for m in re.finditer(rb"[\x20-\x7e]{5,}", data)]

def main():
    report = {"status":"ACB_NATIVE_TEXT_RENDER_SCAN_COMPLETE","read_only":True,"apk_extraction":False,"apk":APK,"libraries":[]}
    with zipfile.ZipFile(APK) as z:
        names=set(z.namelist())
        for name in TARGETS:
            if name not in names:
                report["libraries"].append({"name":name,"found":False})
                continue
            data=z.read(name)
            strings=printable_strings(data)
            deps=sorted(set(re.findall(r"lib[A-Za-z0-9_.+-]+\.so", "\n".join(strings))))
            matches={}
            for pat in PATTERNS:
                rx=re.compile(pat,re.I)
                hits=[]
                for s in strings:
                    if rx.search(s):
                        hits.append(s[:240])
                        if len(hits)>=80: break
                if hits: matches[pat]=hits
            report["libraries"].append({
                "name":name,"found":True,"size":len(data),
                "elf_magic":data[:4].hex(),
                "elf_class":data[4] if len(data)>5 else None,
                "elf_endian":data[5] if len(data)>5 else None,
                "dependency_name_candidates":deps,
                "pattern_matches":matches,
                "warning":"Printable-string scan is heuristic; absence of a match does not prove a capability is absent."
            })
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("STATUS:",report["status"])
    print("APK readable:",Path(APK).is_file())
    for lib in report["libraries"]:
        print("\nLIBRARY:",lib["name"],"| found:",lib.get("found"))
        if lib.get("found"):
            print("SIZE:",lib["size"],"| ELF magic:",lib["elf_magic"],"| class:",lib["elf_class"],"| endian:",lib["elf_endian"])
            print("DEPENDENCY CANDIDATES:",lib["dependency_name_candidates"])
            for pat,hits in lib["pattern_matches"].items():
                print("MATCH",pat,":")
                for h in hits[:25]: print(" ",h)
    print("\nReport:",OUT)
    print("No files extracted, executed, or modified.")

if __name__=="__main__":
    main()
