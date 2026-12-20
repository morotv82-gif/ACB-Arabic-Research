#!/usr/bin/env python3
"""Stage B: exact byte-for-byte copy test for the French subtitle payload.

This is deliberately NOT a serializer. It copies the immutable French payload
to a separate test directory and verifies length and SHA-256 equality.
It never reads or uses non-French localization resources.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path.home() / "ACB_AR_WORK"
SOURCE = ROOT / "source_corrected" / "LocalizationPackage_French_Subtitles.bin"
OUTPUT = ROOT / "roundtrip_tests" / "french_noop_copy.bin"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    if not SOURCE.is_file():
        raise SystemExit(f"French source payload missing: {SOURCE}")
    if SOURCE.resolve() == OUTPUT.resolve():
        raise SystemExit("Refusing to use the source as the output")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    source_hash = sha256(SOURCE)
    source_size = SOURCE.stat().st_size

    # Write only a separate output file; never modify the source.
    with SOURCE.open("rb") as src, OUTPUT.open("wb") as dst:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            dst.write(chunk)
        dst.flush()

    output_hash = sha256(OUTPUT)
    output_size = OUTPUT.stat().st_size
    identical = source_size == output_size and source_hash == output_hash

    print("STATUS:", "EXACT_COPY_VERIFIED" if identical else "EXACT_COPY_FAILED")
    print("Source:", SOURCE)
    print("Output:", OUTPUT)
    print("Source bytes:", source_size)
    print("Output bytes:", output_size)
    print("Source SHA-256:", source_hash)
    print("Output SHA-256:", output_hash)
    print("BYTE_IDENTICAL:", identical)
    print("NOTE: This verifies file copying only; no parsing or serialization occurred.")
    return 0 if identical else 2


if __name__ == "__main__":
    raise SystemExit(main())
