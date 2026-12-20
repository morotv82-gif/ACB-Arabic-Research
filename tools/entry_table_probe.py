#!/usr/bin/env python3
"""Print compact raw-byte probes around localization entry offsets; read-only."""
from pathlib import Path
import struct

ROOT = Path.home() / "ACB_AR_WORK"
SRC = ROOT / "source_corrected"
FILES = (
    "LocalizationPackage_English.bin",
    "LocalizationPackage_English_Subtitles.bin",
)
MARKER = bytes.fromhex("b5 89 83 d2")


def u16(b, p):
    return struct.unpack_from(">H", b, p)[0]


def main():
    for name in FILES:
        path = SRC / name
        if not path.exists():
            print(f"\n[{name}] MISSING")
            continue
        blob = path.read_bytes()
        marker = blob.find(MARKER)
        if marker < 0:
            print(f"\n[{name}] MARKER_MISSING")
            continue
        data = blob[marker + 8:]
        max_index, frag_count = struct.unpack_from(">HH", data, 0)
        p = 4 + frag_count * 4
        table_count = u16(data, p)
        p += 2
        desc = []
        for i in range(table_count):
            first_id, text_off, entries_off = struct.unpack_from(">III", data, p)
            desc.append((first_id, text_off, entries_off))
            p += 12

        print(f"\n===== {name} =====")
        print(f"indexed_size={len(data)} max_index={max_index} fragments={frag_count} tables={table_count}")
        for i, (first_id, text_off, off) in enumerate(desc):
            print(f"\nTABLE {i}: first_id={first_id} text_off={text_off} entries_off={off}")
            for label, pos in (
                ("entry_offset", off),
                ("entry_minus_8", off - 8),
                ("entry_plus_8", off + 8),
            ):
                if 0 <= pos < len(data):
                    chunk = data[pos:min(pos + 48, len(data))]
                    count = u16(data, pos) if pos + 2 <= len(data) else None
                    print(f"{label}={pos} u16={count} hex={chunk.hex(' ')}")
            if off + 4 <= len(data):
                count = u16(data, off)
                print(f"assumed_records_end={off + 4 + count * 4}")
            print(f"text_prefix={data[text_off:min(text_off + 24, len(data))].hex(' ')}")
    print("\nRead-only probe complete; no files modified.")


if __name__ == "__main__":
    main()
