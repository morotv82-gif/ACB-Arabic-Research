#!/usr/bin/env python3
"""Read-only inventory of APK-native redirect/config clues; never extracts game resources."""
from __future__ import annotations
import json, re, subprocess, tempfile, zipfile
from pathlib import Path

PACKAGE = "ch.plum.acbrecomp"
APK_PREFIX = "lib/arm64-v8a/"
MAX_SCAN = 64 * 1024 * 1024
OUT = Path.home() / "ACB_AR_WORK" / "extracted" / "acb_redirect_config_origin_scan.json"

KEY = re.compile(
    rb"config|redirect|prefix|overlay|external|storage|sdcard|files?_dir|"
    rb"/data/|/storage/|/sdcard/|/mnt/|fopen|openat|android_dlopen_ext|"
    rb"hook_fopen|init_hook_param|setenv|getenv|property_get|asset|path",
    re.I
)
ARCHIVE_NAME = re.compile(r"config|redirect|overlay|\.ini$|\.toml$|\.ya?ml$|\.json$", re.I)

def run(args, timeout=60):
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr

def printable_strings(raw: bytes):
    for m in re.finditer(rb"[\x20-\x7e]{5,}", raw):
        value = m.group(0)
        if KEY.search(value):
            yield {"offset": hex(m.start()), "text": value[:240].decode("ascii", "replace")}

def main():
    rc, out, err = run(["cmd", "package", "path", PACKAGE])
    apks = [x.split(":", 1)[1].strip() for x in out.splitlines() if x.startswith("package:")]
    if not apks:
        raise RuntimeError("APK path unavailable: " + out + err)
    apk = Path(apks[0])
    results, skipped, archive_candidates, library_inventory = [], [], [], []
    with zipfile.ZipFile(apk) as z:
        names = z.namelist()
        for n in names:
            if ARCHIVE_NAME.search(n) and not n.endswith("/"):
                info = z.getinfo(n)
                archive_candidates.append({"name": n, "size": info.file_size})
        libs = sorted(n for n in names if n.startswith(APK_PREFIX) and n.endswith(".so"))
        for member in libs:
            info = z.getinfo(member)
            library_inventory.append({"name": member, "size": info.file_size})
            if info.file_size > MAX_SCAN:
                skipped.append({"name": member, "size": info.file_size, "reason": "over 64 MiB safety limit"})
                continue
            raw = z.read(member)
            hits = list(printable_strings(raw))
            results.append({"name": member, "size": len(raw), "keyword_string_count": len(hits),
                            "hits": hits[:250], "truncated": len(hits) > 250})
    obj = {
        "status": "ACB_REDIRECT_CONFIG_ORIGIN_SCAN_COMPLETE",
        "read_only": True, "package": PACKAGE, "apk": str(apk),
        "archive_config_name_candidates": archive_candidates,
        "arm64_library_inventory": library_inventory,
        "scanned_libraries": results, "skipped_libraries": skipped,
        "limitations": [
            "Searches printable ASCII strings and archive filenames only.",
            "Does not read runtime memory or prove any hook is active.",
            "Large libraries over 64 MiB are listed but not scanned.",
            "No APK, game resource, or installed file is modified."
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", obj["status"])
    print("APK CONFIG-NAME CANDIDATES:", len(archive_candidates))
    for x in archive_candidates: print("APK ENTRY:", x)
    print("\nARM64 LIBRARIES:")
    for x in library_inventory: print("LIB:", x["name"], "|", x["size"])
    print("\nSCANNED LIBRARY STRING HITS:")
    for lib in results:
        print("\n###", lib["name"], "| hits:", lib["keyword_string_count"])
        for h in lib["hits"]: print(h["offset"], h["text"])
        if lib["truncated"]: print("... truncated")
    print("\nSKIPPED:")
    for x in skipped: print(x)
    print("\nREPORT:", OUT)
    print("Read-only; APK and game files unchanged.")

if __name__ == "__main__":
    main()
