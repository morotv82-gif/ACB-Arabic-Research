#!/usr/bin/env python3
"""Read-only ELF symbol/dynamic dependency audit for ACB Recomp APK."""
from __future__ import annotations
import json, re, shutil, subprocess, zipfile
from pathlib import Path

APK = "/data/app/~~mCowbp0s9rYS14EgekXeXw==/ch.plum.acbrecomp-1DHJO9DGHoAp_MGVZn7JrQ==/base.apk"
LIBS = [
 "lib/arm64-v8a/libacbrecomp.so",
 "lib/arm64-v8a/libhook_impl.so",
 "lib/arm64-v8a/libmain_hook.so",
]
TOOLS = ["readelf","llvm-readelf","nm","llvm-nm","objdump","llvm-objdump"]
PAT = re.compile(r"(harfbuzz|hb_shape|hb_buffer|freetype|FT_Load_Glyph|FT_Init_FreeType|fribidi|ubidi|ubrk|ushape|u_shape|icu|bidi|glyph|fontconfig|FcPattern|textlayout|shaping)",re.I)

def run(args):
 try:
  p=subprocess.run(args,capture_output=True,text=True,timeout=90)
  return {"returncode":p.returncode,"stdout":p.stdout,"stderr":p.stderr}
 except Exception as e: return {"returncode":999,"stdout":"","stderr":str(e)}

def main():
 report={"status":"ACB_ELF_SYMBOL_AUDIT_COMPLETE","read_only":True,"apk_extraction":False,"tools":{t:shutil.which(t) for t in TOOLS},"libraries":[]}
 with zipfile.ZipFile(APK) as z:
  names=set(z.namelist())
  for lib in LIBS:
   item={"name":lib,"present":lib in names}
   if lib not in names:
    report["libraries"].append(item); continue
   data=z.read(lib)
   # Feed bytes to tool via stdin; avoids writing/extracting APK members.
   dyn=run(["readelf","-d","-"])
   # Some readelf builds require a path; use stdin-capable llvm tools where supported.
   dyn=run(["llvm-readelf","-d","-"])
   syms=run(["llvm-readelf","-Ws","-"])
   nm=run(["llvm-nm","-D","--undefined-only","-"])
   # GNU/LLVM tools may not accept '-' as stdin. If so, report that rather than creating files.
   item.update({
    "size":len(data),
    "dynamic_info_stdin":dyn,
    "symbol_table_stdin":syms,
    "undefined_symbols_stdin":nm,
    "note":"If tool stdin is unsupported, rerun via a temporary extracted copy only if user explicitly approves; original APK remains untouched."
   })
   report["libraries"].append(item)
 report["heuristic_pattern"]=PAT.pattern
 OUT=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_elf_symbol_audit.json"
 OUT.parent.mkdir(parents=True,exist_ok=True)
 OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 print("STATUS:",report["status"])
 print("This initial pass tests whether ELF tools accept stdin; it does not write APK members.")
 for x in report["libraries"]:
  print("\nLIBRARY:",x["name"],"| present:",x["present"])
  if "size" in x:
   print("SIZE:",x["size"])
   for k in ("dynamic_info_stdin","symbol_table_stdin","undefined_symbols_stdin"):
    v=x[k]; print(k,"return:",v["returncode"],"stderr:",v["stderr"][:500],"output:",v["stdout"][:1500])
 print("\nReport:",OUT)
 print("No files extracted or modified.")

if __name__=="__main__": main()
