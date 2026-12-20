#!/usr/bin/env python3
"""Read-only Arabic subtitle tokenizability test against French package fragments.

This checks whether every Arabic translation can be represented by the existing
French subtitle fragment dictionary without changing the package. It does not
serialize a BIN, alter game files, or claim RTL/font support.
"""
from __future__ import annotations

import csv
import hashlib
import json
import struct
from collections import Counter
from pathlib import Path

from french_decode_validation import MARKER, DecodeError, decode_fragments

ROOT = Path.home() / "ACB_AR_WORK"
PACKAGE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
FRENCH_CSV = ROOT / "extracted" / "LocalizationPackage_French_Subtitles.csv"
ARABIC_CSV = ROOT / "github" / "Arabic_Translation_Full.csv"
OUT = ROOT / "extracted" / "arabic_subtitle_fragment_feasibility.json"
EXPECTED_SHA256 = "fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def encode_ref(fragment_index: int, max_index_size: int) -> bytes:
    """Encode one zero-based fragment-table index using the observed token rules."""
    code = fragment_index - 1
    if code < 0:
        raise ValueError("Fragment zero is the empty sentinel")
    mask = max_index_size * 255
    if code < max_index_size:
        return bytes((code,))
    wide = code + mask
    if max_index_size <= wide <= 0xFEFF:
        return struct.pack(">H", wide)
    if code <= 0x7FFF:
        return b"\xff" + struct.pack(">h", code)
    raise ValueError(f"Fragment index {fragment_index} is not encodable")


def read_rows(path: Path, required: set[str]) -> dict[tuple[int, int], dict]:
    require(path.is_file(), f"Missing CSV: {path}")
    result: dict[tuple[int, int], dict] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        require(required.issubset(set(reader.fieldnames or [])),
                f"CSV schema mismatch in {path.name}: {reader.fieldnames}")
        for line, row in enumerate(reader, 2):
            try:
                key = (int(row["table"]), int(row["string_id"]))
            except (TypeError, ValueError):
                raise SystemExit(f"Invalid table/String ID at {path.name}:{line}")
            require(key not in result, f"Duplicate key {key} at {path.name}:{line}")
            result[key] = row
    return result


def build_trie(fragments: list[str], max_index_size: int):
    root: dict = {}
    usable = 0
    skipped_unencodable = 0
    single_chars = set()
    for index, fragment in enumerate(fragments):
        if index == 0 or not fragment:
            continue
        try:
            encode_ref(index, max_index_size)
        except ValueError:
            skipped_unencodable += 1
            continue
        usable += 1
        if len(fragment) == 1:
            single_chars.add(fragment)
        node = root
        for char in fragment:
            node = node.setdefault(char, {})
        # Duplicate fragment strings are harmless; retain the first index.
        node.setdefault(None, index)
    return root, usable, skipped_unencodable, single_chars


def tokenize(text: str, trie: dict) -> tuple[bool, int]:
    """Return (tokenizable, furthest reachable code-point offset)."""
    reachable = bytearray(len(text) + 1)
    reachable[0] = 1
    furthest = 0
    for start in range(len(text)):
        if not reachable[start]:
            continue
        node = trie
        pos = start
        while pos < len(text):
            node = node.get(text[pos])
            if node is None:
                break
            pos += 1
            if None in node and not reachable[pos]:
                reachable[pos] = 1
                if pos > furthest:
                    furthest = pos
    return bool(reachable[len(text)]), (len(text) if reachable[len(text)] else furthest)


def main() -> int:
    for path in (PACKAGE, FRENCH_CSV, ARABIC_CSV):
        require(path.is_file(), f"Required input missing: {path}")

    package = PACKAGE.read_bytes()
    require(len(package) == 140554, "Unexpected French subtitle BIN size")
    require(hashlib.sha256(package).hexdigest() == EXPECTED_SHA256,
            "French subtitle BIN SHA-256 differs from audited baseline")
    marker_pos = package.find(MARKER)
    require(marker_pos >= 0 and package.find(MARKER, marker_pos + 1) < 0,
            "Indexed-data marker missing or ambiguous")
    indexed = package[marker_pos + 8:]
    require(len(indexed) >= 4, "Indexed-data header truncated")
    max_index_size, fragment_count = struct.unpack_from(">HH", indexed, 0)
    require(max_index_size > 0, "Invalid max_index_size")
    fragments = decode_fragments(indexed, fragment_count)

    french = read_rows(FRENCH_CSV, {"table", "string_id", "text"})
    arabic = read_rows(ARABIC_CSV, {"table", "string_id", "text", "arabic_text"})
    require(set(french) == set(arabic),
            f"French/Arabic key coverage differs: French={len(french)}, Arabic={len(arabic)}")

    translation_rows = []
    empty_translations = []
    for key in sorted(arabic):
        source_text = french[key].get("text") or ""
        arabic_source_text = arabic[key].get("text") or ""
        require(source_text == arabic_source_text,
                f"Source-text mismatch at table={key[0]}, String ID={key[1]}")
        translated = arabic[key].get("arabic_text") or ""
        if not translated.strip():
            empty_translations.append(key)
        translation_rows.append((key, translated))
    require(not empty_translations,
            f"Empty Arabic translations found: {len(empty_translations)}")

    trie, usable_fragments, skipped_unencodable, single_chars = build_trie(
        fragments, max_index_size
    )
    failures = []
    unmatched_chars = Counter()
    tokenizable_rows = 0
    total_codepoints = 0
    for key, translated in translation_rows:
        total_codepoints += len(translated)
        ok, furthest = tokenize(translated, trie)
        if ok:
            tokenizable_rows += 1
            continue
        ch = translated[furthest] if furthest < len(translated) else ""
        if ch:
            unmatched_chars[ch] += 1
        if len(failures) < 100:
            failures.append({
                "table": key[0],
                "string_id": key[1],
                "furthest_reachable_offset": furthest,
                "blocking_character": ch,
                "blocking_codepoint": f"U+{ord(ch):04X}" if ch else None,
                "text_preview": translated[:160],
            })

    report = {
        "status": (
            "ARABIC_TEXT_TOKENIZABLE_WITH_EXISTING_FRAGMENTS"
            if tokenizable_rows == len(translation_rows)
            else "ARABIC_TEXT_NOT_FULLY_TOKENIZABLE_WITH_EXISTING_FRAGMENTS"
        ),
        "read_only": True,
        "package_bytes": len(package),
        "package_sha256": hashlib.sha256(package).hexdigest(),
        "max_index_size": max_index_size,
        "fragment_count": fragment_count,
        "usable_encodable_nonempty_fragments": usable_fragments,
        "skipped_unencodable_fragments": skipped_unencodable,
        "single_character_fragment_count": len(single_chars),
        "arabic_rows": len(translation_rows),
        "arabic_codepoints_total": total_codepoints,
        "tokenizable_rows": tokenizable_rows,
        "untokenizable_rows": len(translation_rows) - tokenizable_rows,
        "blocking_character_counts": [
            {
                "character": ch,
                "codepoint": f"U+{ord(ch):04X}",
                "failed_rows_at_first_block": count,
            }
            for ch, count in unmatched_chars.most_common(100)
        ],
        "failure_examples": failures,
        "limitations": [
            "This tests exact Unicode substring coverage by the existing French fragment dictionary only.",
            "It does not create new fragments or serialize/rebuild a package.",
            "It does not prove that the game font contains Arabic glyphs.",
            "It does not test Arabic shaping, ligatures, bidirectional text, or RTL layout.",
            "A successful tokenization result is necessary but not sufficient for in-game Arabic support.",
            "No source BIN, Forge archive, APK, or CSV is modified."
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STATUS:", report["status"])
    print("Arabic rows:", len(translation_rows))
    print("Tokenizable rows:", tokenizable_rows)
    print("Untokenizable rows:", report["untokenizable_rows"])
    print("Usable existing fragments:", usable_fragments)
    print("Blocking characters:", len(unmatched_chars))
    print("Report:", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
