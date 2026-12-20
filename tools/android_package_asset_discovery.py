#!/usr/bin/env python3
"""Read-only discovery of installed ACB/Recomp APKs and packaged font/rendering assets.

Only lists package names, APK/ZIP entry names, sizes and native library names.
Does not extract files, parse game text, or modify installed/game files.
"""
from __future__ import annotations
import json, os, re, shutil, subprocess, zipfile
from pathlib import Path

HOME=Path.home()
GAME=HOME/"storage/shared/Download/1DMP/General/Assassins-Creed-Brotherhood-apkvision/Assassins Creed Brotherhood"
WORK=HOME/"ACB_AR_WORK"
OUT=WORK/"extracted"/"android_package_asset_discovery.json"
MAX_ZIP_ENTRIES=100000
KEY=re.compile(r"(assassin|brother|recomp|font|arab|naskh|sans|harfbuzz|freetype|icu|text|localiz|render|vulkan|gles|unity|unreal)",re.I)

def run(args):
    try:
        p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=15)
        return p.returncode,p.stdout.strip(),p.stderr.strip()
    except Exception as e:
        return 999,"",str(e)

def package_list():
    rc,out,err=run(["pm","list","packages","-3"])
    if rc!=0: return [],{"returncode":rc,"error":err}
    pkgs=[x.split(":",1)[-1].strip() for x in out.splitlines() if x.strip()]
    relevant=[p for p in pkgs if KEY.search(p)]
    return relevant,{"returncode":rc,"third_party_package_count":len(pkgs)}

def apk_paths(package):
    rc,out,err=run(["pm","path",package])
    if rc!=0: return [],err
    return [x.split(":",1)[-1].strip() for x in out.splitlines() if x.startswith("package:")],None

def inspect_zip(path):
    result={"path":path,"readable":False,"entry_count":0,"matched_entries":[],"native_libraries":[],"font_entries":[]}
    try:
        with zipfile.ZipFile(path) as z:
            infos=z.infolist()
            result["readable"]=True
            result["entry_count"]=len(infos)
            for info in infos[:MAX_ZIP_ENTRIES]:
                name=info.filename
                low=name.lower()
                is_so=low.endswith(".so")
                is_font=low.endswith((".ttf",".otf",".ttc",".woff",".woff2",".fnt"))
                if is_so:
                    result["native_libraries"].append({"name":name,"uncompressed_size":info.file_size})
                if is_font:
                    result["font_entries"].append({"name":name,"uncompressed_size":info.file_size})
                if KEY.search(name):
                    result["matched_entries"].append({"name":name,"uncompressed_size":info.file_size})
            if len(infos)>MAX_ZIP_ENTRIES:
                result["entry_scan_truncated"]=True
    except Exception as e:
        result["error"]=str(e)
    return result

def main():
    packages,pm_meta=package_list()
    app_results=[]
    for pkg in packages:
        paths,error=apk_paths(pkg)
        row={"package":pkg,"apk_paths":paths}
        if error: row["pm_path_error"]=error
        row["apk_inspections"]=[inspect_zip(p) for p in paths]
        app_results.append(row)

    local_archives=[]
    if GAME.exists():
        for root,dirs,files in os.walk(GAME):
            dirs[:]=[d for d in dirs if d not in {".git","__pycache__"}]
            for fn in files:
                p=Path(root)/fn
                if p.suffix.lower() in {".apk",".zip",".xapk",".apks"}:
                    local_archives.append(inspect_zip(str(p)))
                elif p.suffix.lower()==".obb":
                    local_archives.append({"path":str(p),"type":"OBB","size":p.stat().st_size,
                                           "note":"Not opened; may contain packed assets."})

    android_data=HOME/"storage/shared/Android/data"
    visible_dirs=[]
    if android_data.exists():
        try:
            visible_dirs=[str(p) for p in android_data.iterdir() if p.is_dir() and KEY.search(p.name)]
        except OSError as e:
            visible_dirs=[f"LIST_ERROR: {e}"]

    report={
        "status":"ANDROID_PACKAGE_ASSET_DISCOVERY_COMPLETE",
        "read_only":True,
        "apk_contents_extracted":False,
        "game_text_parsed":False,
        "packages_query":pm_meta,
        "relevant_installed_packages":app_results,
        "local_game_archives":local_archives,
        "visible_relevant_android_data_directories":visible_dirs,
        "limitations":[
            "Package names may not reveal a game if its application ID is generic.",
            "APK entry names do not prove a native library is loaded or used.",
            "Packed Forge resources are not parsed by this diagnostic.",
            "Android package visibility and storage permissions may limit results."
        ]
    }
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("STATUS:",report["status"])
    print("Read-only:",report["read_only"],"| APK extraction:",report["apk_contents_extracted"])
    print("Package query:",pm_meta)
    print("Relevant installed packages:",len(app_results))
    for app in app_results:
        print("\nPACKAGE:",app["package"])
        for apk in app["apk_inspections"]:
            print(" APK:",apk["path"],"| readable:",apk["readable"],"| entries:",apk["entry_count"])
            print("  FONT ENTRIES:",apk["font_entries"][:30])
            print("  NATIVE LIBRARIES:",apk["native_libraries"][:50])
            print("  MATCHED ENTRIES:",apk["matched_entries"][:60])
    print("\nLocal game archives:",len(local_archives))
    for a in local_archives:
        print("ARCHIVE:",a.get("path"),"| readable:",a.get("readable"),"| fonts:",a.get("font_entries",[]),"| libs:",a.get("native_libraries",[]))
    print("Visible Android/data directories:",visible_dirs)
    print("Report:",OUT)
    print("No files extracted or modified.")

if __name__=="__main__":
    main()
