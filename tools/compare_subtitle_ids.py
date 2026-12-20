#!/usr/bin/env python3
"""Retired tool.

The project now uses French as its sole source language. This script is kept
only so an older local checkout fails safely instead of reading English files.
Use tools/french_subtitle_audit.py instead.
"""


def main() -> int:
    print("This comparison tool is retired: English is out of scope.")
    print("Run: python tools/french_subtitle_audit.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
