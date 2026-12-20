#!/usr/bin/env python3
"""Fallback Android package-manager probe for Termux; read-only."""
from __future__ import annotations
import json, re, shutil, subprocess
from pathlib import Path

HOME=Path.home()
OUT=HOME/"ACB_AR_WORK"/"extracted"/"package_manager_fallback_probe.json"
PAT=re.compile(r"(assassin|brother|recomp|ubisoft|acb|game)",re.I)

def call(args):
    try:
        p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=20)
        return {"command":args,"returncode":p.returncode,"stdout":p.stdout.strip(),"stderr":p.stderr.strip()}
    except Exception as e:
        return {"command":args,"returncode":999,"stdout":"","stderr":str(e)}

def main():
    probes=[]
    for cmd in (["pm","list","packages"],["pm","list","packages","-3"],
                ["cmd","package","list","packages"],["cmd","package","list","packages","-3"]):
        probes.append(call(cmd))
    all_names=[]
    for p in probes:
        for line in p["stdout"].splitlines():
            if line.startswith("package:"):
                name=line.split(":",1)[1].strip()
                if name and name not in all_names: all_names.append(name)
    relevant=[x for x in all_names if PAT.search(x)]
    pm_path=shutil.which("pm")
    cmd_path=shutil.which("cmd")
    report={
        "status":"PACKAGE_MANAGER_FALLBACK_PROBE_COMPLETE",
        "read_only":True,
        "pm_executable":pm_path,
        "cmd_executable":cmd_path,
        "package_name_count":len(all_names),
        "relevant_package_names":relevant,
        "probes":probes,
        "limitations":[
            "Package names may be generic and not contain game-related words.",
            "This probe does not inspect APK contents or establish which libraries are loaded."
        ]
    }
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("STATUS:",report["status"])
    print("pm executable:",pm_path,"| cmd executable:",cmd_path)
    print("Unique package names:",len(all_names))
    print("Relevant package names:",relevant)
    for p in probes:
        print("\nCOMMAND:", " ".join(p["command"]))
        print("RETURN CODE:",p["returncode"])
        print("STDOUT:",p["stdout"][:5000] or "(empty)")
        print("STDERR:",p["stderr"][:1000] or "(empty)")
    print("\nReport:",OUT)
    print("No package or game files modified.")

if __name__=="__main__":
    main()
