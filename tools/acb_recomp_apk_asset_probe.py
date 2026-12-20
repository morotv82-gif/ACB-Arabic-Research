#!/usr/bin/env python3
"""Read-only APK asset probe for the identified ACB Recomp package."""
from __future__ import annotations
import json, subprocess, zipfile
from pathlib import Path

PACKAGES = ["ch.plum.acbrecomp", "org.asurawrath.recompiled"]
OUT = Path.home() / "ACB_AR_WORK" / "extracted" / "acb_recomp_apk_asset_probe.json"
INTEREST = (".so", ".ttf", ".otf", ".ttc")
KEYWORDS = ("font", "arab", "harf", "freetype", "icu", "local", "text", "render", "vulkan", "gles", "unity", "unreal", "recomp")

def run(args):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=20)
        return {"returncode": p.returncode, "stdout": p.stdout.strip(), "stderr": p.stderr.strip()}
    except Exception as e:
        return {"returncode": 999, "stdout": "", "stderr": str(e)}

def main():
    results = []
    for package in PACKAGES:
        r = {"package": package}
        path_result = run(["cmd", "package", "path", package])
        r["path_query"] = path_result
        paths = [line.split(":",1)[1] for line in path_result["stdout"].splitlines()
                 if line.startswith("package:") and ":" in line]
        r["apk_files"] = []
        for raw in paths:
            p = Path(raw)
            entry = {"path": raw, "exists": p.is_file(), "readable": False, "size": None, "assets": []}
            try:
                if p.is_file():
                    entry["size"] = p.stat().st_size
                    with zipfile.ZipFile(p) as z:
                        names = z.namelist()
                    entry["readable"] = True
                    entry["assets"] = [n for n in names if n.lower().endswith(INTEREST) or any(k in n.lower() for k in KEYWORDS)]
            except Exception as e:
                entry["error"] = str(e)
            r["apk_files"].append(entry)
        results.append(r)
    report = {
        "status": "ACB_RECOMP_APK_ASSET_PROBE_COMPLETE",
        "read_only": True,
        "apk_extraction": False,
        "packages": results,
        "limitations": [
            "APK entry names only; no libraries or fonts were extracted or executed.",
            "A library filename does not prove that the game loads or uses it.",
            "Unreadable APK paths require a different inspection route."
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", report["status"])
    for r in results:
        print("\nPACKAGE:", r["package"])
        print("PATH QUERY:", r["path_query"])
        for a in r["apk_files"]:
            print("APK:", a["path"], "| exists:", a["exists"], "| readable:", a["readable"], "| size:", a["size"])
            print("RELEVANT ENTRIES:", a["assets"][:250])
            if "error" in a: print("ERROR:", a["error"])
    print("\nReport:", OUT)
    print("Read-only; no APK extraction or modification.")

if __name__ == "__main__":
    main()
