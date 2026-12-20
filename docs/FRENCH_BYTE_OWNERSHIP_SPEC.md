# French subtitle payload — byte ownership and no-op serialization specification

Status: ownership coverage and independent field-model audit verified; first no-op field writer implemented but awaiting Termux execution.

## Scope and immutable inputs

This specification applies only to the extracted French subtitle payload:

`$HOME/ACB_AR_WORK/source_corrected/LocalizationPackage_French_Subtitles.bin`

Baseline:
- Size: 140,554 bytes.
- SHA-256: `fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0`.
- French CSV: 4,925 rows; all decoded strings match the CSV.
- Four original tables and 3,111 fragments.

No other language package or English text source is in scope. The source BIN and CSV are immutable. All experiments write to new files below `$HOME/ACB_AR_WORK/roundtrip_tests/`.

## Verified byte ownership

The latest ownership report has:
- `BYTE_OWNERSHIP_MAP_COMPLETE`
- 12 non-overlapping contiguous segments.
- 10 understood segments and 2 unknown-preserve segments.
- Every package byte assigned exactly once.
- No uncovered gap and no overlapping ownership intervals.

Unknown-preserve ranges, using absolute package offsets and half-open intervals:
| Range | Length | Required treatment |
|---|---:|---|
| [0, 164) | 164 | Preserve byte-for-byte; package prefix is not fully understood |
| [140538, 140554) | 16 | Preserve byte-for-byte; unclassified indexed-data tail |

The 16-byte tail is:
`0b f9 5b f6 dc 88 fa 81 d3 fe c8 fa 81 1c 2c 33`

The 164-byte prefix and 16-byte tail are opaque data, not padding. No serializer stage may omit, normalize, regenerate, or zero-fill them.

## Known indexed-data layout

Indexed data begins at absolute package offset 164 and is 140,390 bytes long.

The inventory reports these regions in indexed-data-relative offsets; add 164 to obtain absolute package offsets:

| Structure | Indexed range | Absolute package range |
|---|---:|---:|
| Header / fragment / table metadata region | [0, 12,498) | [164, 12,662) |
| Table 0 entry directory | [12,498, 12,570) | [12,662, 12,734) |
| Table 1 entry directory | [12,570, 13,194) | [12,734, 13,358) |
| Table 2 entry directory | [13,194, 25,742) | [13,358, 25,906) |
| Table 3 entry directory | [25,742, 32,198) | [25,906, 32,362) |
| Table 0 declared text | [32,198, 32,389) | [32,362, 32,553) |
| Table 1 declared text | [32,389, 35,426) | [32,553, 35,590) |
| Table 2 declared text | [35,426, 100,885) | [35,590, 101,049) |
| Table 3 declared text | [100,885, 140,374) | [101,049, 140,538) |
| Unknown indexed tail | [140,374, 140,390) | [140,538, 140,554) |

The metadata region is deliberately kept as one ownership unit here. Its internal fields are parsed by the French decoder/inventory, but the no-op writer must preserve raw metadata bytes until each subfield's exact serialization contract is independently established.

### Table facts

| Table | Rows | Entry-directory bytes | Declared text bytes |
|---|---:|---:|---:|
| 0 | 18 | 72 | 191 |
| 1 | 156 | 624 | 3,037 |
| 2 | 3,137 | 12,548 | 65,459 |
| 3 | 1,614 | 6,456 | 39,489 |

String IDs, table membership, row order, and decoded French text are fixed invariants for the first no-op round-trip.

### Decoder boundary alias

Table 1's last entry declares its end at indexed offset 35,426, while the reference-compatible decoder consumes one additional byte when decoding a multi-byte token. Table 2's declared text begins at indexed offset 35,426. The extra read is a decoder boundary overshoot, not a second owner of that byte. Do not move either table boundary to compensate.

## No-op serializer contract

The first serializer is a preservation test, not a localization editor.

1. Read only the French source BIN and the French inventory/CSV validation inputs.
2. Verify the baseline source size and SHA-256 before processing.
3. Parse and retain the original four-table structure and fragment table in their original order.
4. Preserve the 164-byte package prefix verbatim.
5. Preserve the 16-byte unknown tail verbatim.
6. Preserve every unknown or unclassified byte range verbatim.
7. Preserve String IDs, table membership, row order, entry counts, fragment indexes, descriptor values, and all values not explicitly proven safe to regenerate.
8. Do not split tables, reorder fragments, rebuild the fragment dictionary, insert Arabic, or alter French strings.
9. Write to a new output path. Never overwrite the source BIN, extracted CSV, or inventory.
10. Reparse the output with the French-only decoder and regenerate its ownership map.

## Acceptance criteria

A no-op serialization passes only if all checks pass:

- Output length is valid and all declared offsets are in bounds.
- Output parses without exceptions.
- Four tables and 3,111 fragments remain in the same order.
- All 4,925 String IDs, table memberships, and row order match the baseline.
- All 4,925 decoded French strings match the baseline CSV exactly.
- Prefix, unknown tail, and every preserved opaque range are byte-identical.
- No understood-region overlaps or unaccounted bytes exist.
- The output ownership map covers every output byte exactly once.
- A second parse/serialize cycle is byte-identical to the first output; if not, differences must be explained before proceeding.

A passing result proves only a structurally and semantically faithful no-op payload rebuild. It does not prove that the game accepts a replaced Forge resource, that Arabic glyphs exist, or that Arabic shaping/RTL/BiDi work.

## Implementation sequence

1. Implement a parser model that retains both decoded values and original raw byte slices for every owned segment.
2. Add strict source identity, bounds, interval-coverage, and overlap assertions.
3. Implement a no-op writer that emits preserved raw segments without canonicalizing unknown data.
4. Add parse-after-write comparisons and an output ownership-map check.
5. Add second-cycle stability testing.
6. Only after these gates pass, design controlled text replacement and table-capacity handling. Keep the original four tables for the no-op stage; do not apply the exploratory seven-subtable split plan.


## First field-writer implementation

The first field-regenerated no-op writer is now available as
`tools/french_noop_field_writer.py`. It reconstructs the indexed header,
fragment table, table count, descriptors, and entry directories from the
audited field values. It preserves the package prefix, encoded text spans,
and unknown tail as exact raw bytes.

The writer requires the independent field-model audit to have passed. It
assigns every output byte exactly once, reparses the candidate, independently
decodes all French rows against the French CSV, and rejects any output that is
not byte-identical to the immutable baseline. It writes only to
`roundtrip_tests/french_noop_field_writer.bin`.

This implementation is not yet considered validated until the user runs it
locally and obtains `FIELD_NOOP_WRITE_VERIFIED`. No text replacement,
fragment insertion, table splitting, Forge modification, or Arabic rendering
test is included in this stage.


## Stage C3 execution record

The first field-regenerated no-op writer passed in Termux. It regenerated the indexed header, fragment records, table count, descriptors, and entry directories; preserved the raw text spans and all 180 opaque bytes; independently decoded all 4,925 French rows; and produced a 140,554-byte output with the exact baseline SHA-256. The immutable source and CSV were not modified.

The writer supports a chained `--input` / `--output` pass. A second cycle remains pending and must consume the first writer output as its input, write to a separate path, and match the same baseline bytes and SHA-256.
