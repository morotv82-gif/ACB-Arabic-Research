#!/usr/bin/env python3
"""Read-only diagnostic for the French Table 1/2 one-byte span overlap.

Prints final/initial entry boundaries and raw bytes around the shared offset,
plus the unclassified tail bytes. It does not alter any source or report file.
"""
from __future__ import annotations

import csv
import struct
from pathlib import Path

from french_decode_validation import (
    BIN_PATH, CSV_PATH, MARKER, decode_fragments, decode_table
)

def main() -> int:
    blob = BIN_PATH.read_bytes()
    marker_pos = blob.find(MARKER)
    if marker_pos < 0 or blob.find(MARKER, marker_pos + 1) >= 0:
        raise SystemExit("French marker missing or ambiguous")
    data_start = marker_pos + 8
    data = blob[data_start:]
    max_index_size, fragment_count = struct.unpack_from(">HH", data, 0)
    index_mask = max_index_size * 255
    descriptor_pos = 4 + fragment_count * 4
    table_count = struct.unpack_from(">H", data, descriptor_pos)[0]
    descriptor_start = descriptor_pos + 2
    descriptors = [
        struct.unpack_from(">III", data, descriptor_start + i * 12)
        for i in range(table_count)
    ]
    fragments = decode_fragments(data, fragment_count)

    decoded = []
    for i, (first_id, text_offset, entries_offset) in enumerate(descriptors):
        rows = decode_table(
            data, first_id, text_offset, entries_offset,
            max_index_size, index_mask, fragments
        )
        decoded.append(rows)

    if table_count < 3:
        raise SystemExit("Expected at least three French subtitle tables")

    left_table, right_table = 1, 2
    left_desc, right_desc = descriptors[left_table], descriptors[right_table]
    left_rows, right_rows = decoded[left_table], decoded[right_table]
    left_last = left_rows[-1]
    right_first = right_rows[0]
    left_end = left_desc[1] + left_last["consumed_end"]
    right_start = right_desc[1]
    shared = left_end - right_start

    print("STATUS: FRENCH_BOUNDARY_DIAGNOSTIC")
    print("All decoded rows:", sum(map(len, decoded)))
    print("Table 1 last row:")
    print(" ", {k: left_last[k] for k in (
        "string_id", "encoded_start", "encoded_end",
        "consumed_end", "boundary_overshoot"
    )})
    print("Table 1 text offset:", left_desc[1])
    print("Table 1 actual consumed end (exclusive):", left_end)
    print("Table 2 first row:")
    print(" ", {k: right_first[k] for k in (
        "string_id", "encoded_start", "encoded_end",
        "consumed_end", "boundary_overshoot"
    )})
    print("Table 2 text offset:", right_start)
    print("Computed shared span bytes:", shared)
    print("Boundary bytes (indexed-data offsets):")
    lo = max(0, right_start - 8)
    hi = min(len(data), max(left_end, right_start) + 8)
    for pos in range(lo, hi):
        marks = []
        if pos == right_start:
            marks.append("TABLE2_TEXT_START")
        if pos == left_end - 1:
            marks.append("TABLE1_LAST_CONSUMED_BYTE")
        print(f"  {pos:6d}: {data[pos]:02X}" +
              (("  [" + ", ".join(marks) + "]") if marks else ""))

    print("Tail after last understood Table 3 text:")
    table3_last = decoded[3][-1]
    table3_end = descriptors[3][1] + table3_last["consumed_end"]
    print("  Table 3 text end (exclusive):", table3_end)
    print("  Indexed-data length:", len(data))
    print("  Tail length:", len(data) - table3_end)
    print("  Tail hex:", data[table3_end:].hex(" "))

    print("Note: this diagnostic describes observed bytes only; it does not")
    print("decide whether the shared byte is intentional or a parser-boundary issue.")
    print("No files were modified.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
