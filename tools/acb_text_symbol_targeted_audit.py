#!/usr/bin/env python3
"""Focused read-only search for text shaping/font APIs in the ACB Recomp native ELF."""
from __future__ import annotations
import json, re, subprocess, zipfile
from pathlib import Path

APK="/data/app/~~mCowbp0s9rYS14EgekXeXw==/ch.plum.acbrecomp-1DHJO9DGHoAp_MGVZn7JrQ==/base.apk"
LIB="lib/arm64-v8a/libacbrecomp.so"
CATEGORIES={
 "harfbuzz": re.compile(r"harfbuzz|\bhb_[A-Za-z0-9_]+",re.I),
 "freetype": re.compile(r"freetype|\bFT_(?:Init_FreeType|New_Face|Load_Glyph|Get_Char_Index|Set_Char_Size|Done_Face)\b",re.I),
 "icu_bidi_shaping": re.compile(r"\b(?:ubidi|ubrk|ushape|u_shape|u_str[A-Za-z0-9_]*|icu_[A-Za-z0-9_]*)\b",re.I),
 "fribidi": re.compile(r"fribidi",re.I),
 "text_font_apis": re.compile(r"(?:D3DXCreateFont|ID3DXFont|DrawText|TextOut|CreateFont|FontFace|GetGlyph|GlyphIndex|GetTextExtent|TextLayout)",re.I),
 "unicode_conversion": re.compile(r"(?:MultiByteToWideChar|WideCharToMultiByte|utf8_to_utf16|utf16_to_utf8|codecvt_utf8|wstring_convert|tm_u2w)",re.I),
}
def run(data):
 p=subprocess.run(["llvm-readelf","-Ws","-"],input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=120)
 return p.returncode,p.stdout.decode("utf-8","replace"),p.stderr.decode("utf-8","replace")
def strings(data):
 return [m.group().decode("latin1","replace") for m in re.finditer(rb"[\x20-\x7e]{5,}",data)]
def main():
 out=Path.home()/"ACB_AR_WORK"/"extracted"/"acb_text_symbol_targeted_audit.json"
 with zipfile.ZipFile(APK) as z: data=z.read(LIB)
 rc,sym,err=run(data); ss=strings(data)
 report={"status":"ACB_TEXT_SYMBOL_TARGETED_AUDIT_COMPLETE","read_only":True,"apk_extraction":False,"library":LIB,"size":len(data),"readelf_returncode":rc,"readelf_stderr":err,"categories":{}}
 for name,rx in CATEGORIES.items():
  sy=[x.strip() for x in sym.splitlines() if rx.search(x)]
  st=[x for x in ss if rx.search(x)]
  report["categories"][name]={"symbol_matches":sy[:100],"symbol_match_count":len(sy),"string_matches":st[:100],"string_match_count":len(st)}
 out.parent.mkdir(parents=True,exist_ok=True); out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 print("STATUS:",report["status"],"| ELF symbols readable:",rc==0,"| library bytes:",len(data))
 for name,v in report["categories"].items():
  print("\nCATEGORY:",name,"| symbol matches:",v["symbol_match_count"],"| string matches:",v["string_match_count"])
  for x in v["symbol_matches"][:30]: print(" SYMBOL:",x[:300])
  for x in v["string_matches"][:30]: print(" STRING:",x[:300])
 print("\nReport:",out)
 print("No APK members written; no game files modified.")
if __name__=="__main__": main()
