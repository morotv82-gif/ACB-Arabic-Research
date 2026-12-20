#!/usr/bin/env python3
"""Read-only inventory of likely font/rendering assets for ACB Android research.

Does not parse or export game text, does not modify files, and does not scan
large Forge payload contents. It records paths, sizes, file signatures, and
shared-library names only.
"""
from __future__ import annotations
import json, os, struct
from pathlib import Path

HOME = Path.home()
GAME = HOME / "storage/shared/Download/1DMP/General/Assassins-Creed-Brotherhood-apkvision/Assassins Creed Brotherhood"
WORK = HOME / "ACB_AR_WORK"
ROOTS = [
    ("GAME_FILES", GAME),
    ("WORKSPACE", WORK),
    ("ANDROID_DATA", HOME / "storage/shared/Android/data"),
    ("SYSTEM_FONTS", Path("/system/fonts")),
]
FONT_EXTS = {".ttf", ".otf", ".ttc", ".woff", ".woff2", ".fnt", ".font", ".pvr", ".sdf"}
LIB_EXTS = {".so"}
FONT_MAGIC = {
    b"\x00\x01\x00\x00": "TrueType",
    b"OTTO": "OpenType/CFF",
    b"ttcf": "TrueType Collection",
    b"wOFF": "WOFF",
    b"wOF2": "WOFF2",
    b"true": "Apple TrueType",
    b"typ1": "PostScript Type 1",
}
SKIP_DIRS = {".git", "__pycache__", "node_modules"}
MAX_FILES = 50000
MAX_DEPTH = 12

def depth_of(path: Path, root: Path) -> int:
    try:
        return len(path.relative_to(root).parts)
    except Exception:
        return 999

def inspect_file(path: Path):
    try:
        st = path.stat()
        with path.open("rb") as f:
            head = f.read(64)
        magic = FONT_MAGIC.get(head[:4], "")
        ext = path.suffix.lower()
        likely_font = ext in FONT_EXTS or bool(magic)
        likely_lib = ext in LIB_EXTS or head[:4] == b"\x7fELF"
        if not (likely_font or likely_lib):
            return None
        return {
            "path": str(path),
            "size": st.st_size,
            "extension": ext,
            "signature": head[:16].hex(),
            "recognized_font_signature": magic or None,
            "elf_shared_object": bool(likely_lib),
        }
    except (OSError, PermissionError):
        return None

def main():
    results = []
    root_status = []
    scanned = 0
    for label, root in ROOTS:
        exists = root.exists()
        root_status.append({"label": label, "path": str(root), "exists": exists})
        if not exists:
            continue
        if root.is_file():
            item = inspect_file(root)
            if item:
                item["root"] = label
                results.append(item)
            continue
        for current, dirs, files in os.walk(root, topdown=True):
            cur = Path(current)
            if depth_of(cur, root) >= MAX_DEPTH:
                dirs[:] = []
            else:
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
            for name in files:
                scanned += 1
                if scanned > MAX_FILES:
                    break
                p = cur / name
                item = inspect_file(p)
                if item:
                    item["root"] = label
                    results.append(item)
            if scanned > MAX_FILES:
                break
        if scanned > MAX_FILES:
            break

    results.sort(key=lambda x: (x["root"], x["path"].lower()))
    report = {
        "status": "FONT_RENDER_ASSET_INVENTORY_COMPLETE",
        "read_only": True,
        "text_resources_parsed": False,
        "game_archives_modified": False,
        "roots": root_status,
        "files_examined": scanned,
        "candidate_count": len(results),
        "font_candidates": [x for x in results if x["recognized_font_signature"] or x["extension"] in FONT_EXTS],
        "native_library_candidates": [x for x in results if x["elf_shared_object"] or x["extension"] in LIB_EXTS],
        "all_candidates": results,
        "limitations": [
            "A missing candidate does not prove the game has no font; fonts may be packed or embedded.",
            "This inventory does not establish Arabic glyph coverage, shaping, RTL, or BiDi support.",
            "Android app-private directories may be inaccessible to Termux."
        ]
    }
    outdir = WORK / "extracted"
    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / "font_render_asset_inventory.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", report["status"])
    print("Read-only:", report["read_only"], "| text resources parsed:", report["text_resources_parsed"])
    print("Files examined:", scanned, "| candidates:", len(results))
    for r in root_status:
        print(f'ROOT {r["label"]}: exists={r["exists"]} path={r["path"]}')
    print("FONT CANDIDATES:", len(report["font_candidates"]))
    for x in report["font_candidates"][:100]:
        print(f'FONT [{x["root"]}] {x["size"]} bytes | {x["recognized_font_signature"] or x["extension"]} | {x["path"]}')
    print("NATIVE LIBRARIES:", len(report["native_library_candidates"]))
    for x in report["native_library_candidates"][:100]:
        print(f'LIB  [{x["root"]}] {x["size"]} bytes | {x["path"]}')
    if len(report["font_candidates"]) > 100 or len(report["native_library_candidates"]) > 100:
        print("Output lists capped at 100 entries per category; full report is JSON.")
    print("Report:", out)
    print("No game files or source resources modified.")

if __name__ == "__main__":
    main()
