#!/usr/bin/env python3
"""Read-only Arabic font coverage and OpenType shaping-table audit."""
from __future__ import annotations
import importlib.util, json, shutil
from pathlib import Path

HOME = Path.home()
REPORT = HOME / "ACB_AR_WORK/extracted/font_render_asset_inventory.json"
OUT = HOME / "ACB_AR_WORK/extracted/arabic_font_capability_audit.json"
ARABIC_CORE = list(range(0x0621, 0x064B))
ARABIC_EXTRA = [0x0671, 0x067E, 0x0686, 0x0698, 0x06A9, 0x06AF, 0x06CC]
ARABIC_MARKS = list(range(0x064B, 0x0660))
ARABIC_PUNCT = [0x060C, 0x061B, 0x061F, 0x066A, 0x066B, 0x066C, 0x06D4]
ARABIC_DIGITS = list(range(0x0660, 0x066A))
REQUIRED = sorted(set(ARABIC_CORE + ARABIC_EXTRA + ARABIC_MARKS + ARABIC_PUNCT + ARABIC_DIGITS))
SHAPING_FEATURES = {"init", "medi", "fina", "isol", "rlig", "calt", "liga", "dlig", "mark", "mkmk"}
CANDIDATE_NAMES = {
    "NotoNaskhArabic-Regular.ttf", "NotoNaskhArabic-Bold.ttf",
    "NotoNaskhArabicUI-Regular.ttf", "NotoNaskhArabicUI-Bold.ttf",
    "MiSansArabicVF.ttf"
}

def main():
    if not REPORT.exists():
        raise SystemExit(f"Missing inventory report: {REPORT}")
    data = json.loads(REPORT.read_text(encoding="utf-8"))
    fonts = data.get("font_candidates", [])
    counts = {}
    for item in fonts:
        counts[item.get("root", "UNKNOWN")] = counts.get(item.get("root", "UNKNOWN"), 0) + 1
    game_work = [x for x in fonts if x.get("root") in {"GAME_FILES", "WORKSPACE"}]
    system_targets = [x for x in fonts if Path(x["path"]).name in CANDIDATE_NAMES]
    module_available = importlib.util.find_spec("fontTools") is not None
    tools = {name: shutil.which(name) for name in ("fc-query", "otfinfo", "hb-shape")}
    results = []
    if module_available:
        from fontTools.ttLib import TTFont
        for item in system_targets + game_work:
            p = Path(item["path"])
            row = {"path": str(p), "root": item.get("root"), "size": item.get("size")}
            try:
                font = TTFont(str(p), lazy=True)
                cmap = {}
                for table in font["cmap"].tables:
                    if table.isUnicode():
                        cmap.update(table.cmap)
                present = [cp for cp in REQUIRED if cp in cmap]
                missing = [cp for cp in REQUIRED if cp not in cmap]
                tables = set(font.keys())
                def features(tag):
                    if tag not in font:
                        return []
                    fl = font[tag].table.FeatureList
                    return sorted({x.FeatureTag for x in fl.FeatureRecord}) if fl else []
                def scripts(tag):
                    if tag not in font:
                        return []
                    sl = font[tag].table.ScriptList
                    return sorted({x.ScriptTag for x in sl.ScriptRecord}) if sl else []
                gsub_features = features("GSUB")
                gpos_features = features("GPOS")
                row.update({
                    "status": "FONT_PARSED",
                    "glyph_codepoints_present": len(present),
                    "glyph_codepoints_required": len(REQUIRED),
                    "missing_codepoints": [f"U+{cp:04X}" for cp in missing],
                    "gsub_features_relevant": sorted(set(gsub_features) & SHAPING_FEATURES),
                    "gpos_features_relevant": sorted(set(gpos_features) & SHAPING_FEATURES),
                    "gsub_scripts": scripts("GSUB"),
                    "gpos_scripts": scripts("GPOS"),
                    "has_gsub": "GSUB" in tables,
                    "has_gpos": "GPOS" in tables,
                    "is_variable_font": "fvar" in tables,
                })
                font.close()
            except Exception as e:
                row.update({"status": "PARSE_ERROR", "error": str(e)})
            results.append(row)
    else:
        for item in system_targets + game_work:
            results.append({"path": item["path"], "root": item.get("root"),
                            "status": "NOT_PARSED_FONTTOOLS_UNAVAILABLE"})
    report = {
        "status": "ARABIC_FONT_CAPABILITY_AUDIT_COMPLETE",
        "read_only": True,
        "inventory_candidate_counts_by_root": counts,
        "game_and_workspace_font_candidates": game_work,
        "target_system_arabic_fonts": system_targets,
        "fontTools_available": module_available,
        "other_tool_availability": tools,
        "required_codepoint_count": len(REQUIRED),
        "font_results": results,
        "limitations": [
            "Font glyph coverage and OpenType tables do not prove the game loads or uses a font.",
            "GSUB/GPOS feature presence does not prove the game invokes Arabic shaping correctly.",
            "This does not test visual RTL/BiDi ordering or in-game rendering."
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("STATUS:", report["status"])
    print("Font candidates by root:", counts)
    print("Game/workspace font candidates:", len(game_work))
    for x in game_work:
        print("GAME/WORK FONT:", x["path"], "|", x["size"], "bytes")
    print("Target system Arabic fonts:", len(system_targets))
    for x in system_targets:
        print("SYSTEM FONT:", x["path"], "|", x["size"], "bytes")
    print("fontTools available:", module_available)
    print("Other tools:", tools)
    for r in results:
        print("\nFONT:", r["path"])
        print("STATUS:", r["status"])
        if r["status"] == "FONT_PARSED":
            print("Coverage:", r["glyph_codepoints_present"], "/", r["glyph_codepoints_required"])
            print("Missing:", " ".join(r["missing_codepoints"]) or "none")
            print("GSUB shaping features:", r["gsub_features_relevant"])
            print("GPOS shaping features:", r["gpos_features_relevant"])
            print("GSUB scripts:", r["gsub_scripts"], "| GPOS scripts:", r["gpos_scripts"])
            print("GSUB:", r["has_gsub"], "| GPOS:", r["has_gpos"], "| Variable:", r["is_variable_font"])
        elif r.get("error"):
            print("ERROR:", r["error"])
    print("\nReport:", OUT)
    print("No fonts or game files modified.")

if __name__ == "__main__":
    main()
