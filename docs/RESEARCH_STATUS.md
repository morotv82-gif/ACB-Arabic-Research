# Research status — Assassin's Creed Brotherhood Arabic localization

Last updated: 2026-12-20

## Active language decision

**French is the sole source language for the localization workflow.**
English package files, extracted English text, and English/French comparisons are out of scope. Do not use English to fill gaps, validate French strings, or guide translation. The current work is based on the French subtitles package only.

## Current objective

Build a non-destructive Arabic localization workflow for the Android recompilation of Assassin's Creed Brotherhood. Keep original game files untouched; all experiments must use working copies or mod/VFS overlays.

## Confirmed French source assets

- The corrected French subtitle package was extracted locally from `DataPC.forge`:
  - Resource: `LocalizationPackage_French_Subtitles`
  - Forge resource offset: `43381208`
  - Index length: `140558`
  - Extracted payload: `140554` bytes, beginning at resource offset + 444.
- The local French subtitle extractor emitted 4,925 rows across four tables.
- The French entry-directory audit reported all four table directories as scanned, with monotonic end offsets and text offsets inside the indexed data region.
- These structural checks are encouraging but do not prove every text boundary is correct.
- Sample text output previously showed concatenated sentence fragments in some rows. French remains the sole source, but its text segmentation still needs quality review.

## French-only workflow

1. Audit the French subtitle CSV and binary package only.
2. Review flagged rows and table boundaries without changing source data.
3. Keep questionable tables unchanged until each is repaired and verified individually.
4. Preserve all original French String IDs.
5. Translate French source strings into Arabic only after their boundaries are sufficiently understood.
6. Establish a reliable parse/serialize round-trip on an unchanged French package before editing any strings.

The read-only quality audit is `tools/french_subtitle_audit.py`. It reports table distributions, duplicate IDs, suspicious text characteristics, and sample rows for manual review. Its heuristics are review hints, not automatic corruption decisions.

## Agreed handling of problematic tables

- Leave problematic tables unchanged for now.
- When reached, repair each problematic table individually.
- Preserve every original String ID.
- Do not overwrite or rebuild a table until its structure and round-trip behavior are verified.
- Keep successful and problematic tables distinguishable in reports.

## Arabic rendering risks

A Unicode Arabic font alone is not sufficient. Correct display may also require:
- right-to-left (RTL) layout handling;
- Arabic contextual shaping (joining forms);
- correct bidirectional handling for mixed Arabic/Latin text, numbers, and punctuation;
- a font with Arabic glyph coverage.

The game renderer's support for these requirements has not yet been established. Do not claim Arabic text will render correctly until tested in-game.

## Safety and repository policy

- Never commit game archives, Forge files, APK/OBB files, extracted game assets, or copyrighted game text.
- Keep those files only in the user's local Termux workspace.
- This repository may contain scripts, methodology notes, schemas, and small non-copyrighted diagnostic summaries only.
- Do not modify original game files. Prefer a mod/VFS overlay if the engine supports the target resource.

## Current status

Research and extraction are exploratory. French subtitles are the only active language source. No Arabic translation package has been created, no game resource has been modified, and no successful in-game Arabic rendering has been demonstrated.


## Encoder feasibility checkpoint — 2026-12-20

The read-only French encoder feasibility test reported:
- 4,925 French rows verified against the French CSV;
- 109 distinct characters in the source text;
- zero characters without an encodable existing one-character fragment;
- zero in-memory encode/decode mismatches.

The estimated encoded text totals are 671 bytes (Table 0), 9,221 bytes (Table 1), 177,856 bytes (Table 2), and 107,680 bytes (Table 3). Tables 2 and 3 exceed the 65,535-byte UInt16 end-offset limit if each is rebuilt as one table. This is a layout constraint, not evidence of corruption.

A read-only greedy split planner, `tools/french_table_split_plan.py`, has been added. It estimates UInt16-safe sub-table partitions while retaining original row order and String IDs. It does not serialize or modify package data. Its output must be reviewed before designing a serializer.


## No-op serializer layout inventory stage — 2026-12-20

Added `tools/french_package_layout_inventory.py`, a read-only French-only inventory tool. It classifies the indexed-data header/fragment table, table descriptor array, each entry directory, and each encoded-text span as understood regions. It reports unclassified gaps as unknown bytes, checks overlaps among understood regions, and records SHA-256 baselines for the French payload and CSV. It does not modify either input.

Added `docs/SERIALIZER_DESIGN.md` with staged gates for inventory review, exact-copy verification, later parse/serialize/parse validation, and stability testing. The first no-op round-trip must preserve the original four tables and original fragment table; the proposed seven-subtable partition is deferred until a serializer is proven. No serializer has been implemented yet.


## Binary layout inventory result — 2026-12-20

The first layout inventory completed with all 4,925 French rows matching the French CSV. It identified one one-byte overlap between the decoded Table 1 text span and the Table 2 text start, plus a 16-byte unclassified tail at the end of indexed data. These are unresolved observations, not confirmed corruption or disposable padding.

Added `tools/french_boundary_overlap_diagnostic.py` to print the final Table 1 entry, first Table 2 entry, raw bytes around the shared boundary, and exact tail bytes. It is read-only. Serializer implementation remains blocked until these bytes and all unknown regions are understood/preserved.


## Boundary interpretation correction — 2026-12-20

The first layout inventory defined each text region using the decoder's physical read extent (`consumed_end`). This made a one-byte overlap appear at the Table 1/2 boundary because Table 1's final multi-byte fragment token crosses its final declared EndOffset by one byte. The table's declared span instead ends at `text_offset + final EndOffset`, exactly where Table 2's declared text span begins.

Updated `tools/french_package_layout_inventory.py` to report two separate concepts:
- declared text span, based on the table's final EndOffset;
- decoder read extent, including any token-boundary overshoot.

The previous overlap should therefore be treated as a measurement/interpretation artifact unless further evidence shows otherwise. The final 16-byte tail must be re-evaluated using declared spans; it remains unclassified and must be preserved byte-for-byte. No serializer has been implemented.


## Field-model and first writer checkpoint — 2026-12-20

The French field-level parser completed with `FIELD_MODEL_PARSED`: all 4,925 French IDs/texts matched the French CSV, and all 12 ownership raw slices were retained and hash-verified.

The independent audit then completed with `FIELD_MODEL_AUDIT_PASSED`. It independently reconciled the indexed header, 3,111 fragment records, four descriptors, all entry-directory records, String ID arithmetic, EndOffset monotonicity/bounds, and all 4,925 independently decoded French strings. The 12 ownership intervals cover the 140,554-byte package exactly once; the two opaque ranges total 180 bytes.

Added `tools/french_noop_field_writer.py`, the first field-regenerated no-op writer. It regenerates the indexed header, fragment records, table count, descriptors, and entry directories from audited field values; it preserves the opaque prefix, encoded text spans, and unknown tail byte-for-byte. It must produce a byte-identical candidate and independently decode all French rows before reporting success.

**Current gate:** writer code is committed but has not yet been executed in the user's Termux environment. Do not claim serializer validation until `FIELD_NOOP_WRITE_VERIFIED` is observed. No Arabic text, Forge resource, APK/OBB, or installed game file has been changed.


## Stage C3 result — first field-regenerated no-op pass — 2026-12-20

The user executed `tools/french_noop_field_writer.py` successfully in Termux:
- `FIELD_NOOP_WRITE_VERIFIED`;
- 140,554-byte output;
- output SHA-256 exactly matches the immutable French baseline;
- field regeneration covered the indexed header, 3,111 fragment records, table count, four descriptors, and four entry directories;
- 180 opaque bytes across two ranges were preserved;
- all 4,925 French rows were independently decoded and matched the French CSV.

This is the first successful field-regenerated no-op serialization. It does not yet prove stability over a second cycle, changed-text encoding, Forge replacement, or game acceptance.

The writer now supports explicit input/output paths for a chained second pass. The next gate is to serialize the first output into a distinct cycle-2 output and require exact byte identity again.


## Stage D — two-cycle no-op stability passed — 2026-12-20

The user executed the writer with the first no-op output as input and a distinct cycle-2 output path. The run returned `FIELD_NOOP_WRITE_VERIFIED`; input/output sizes were both 140,554 bytes, the SHA-256 remained identical to the immutable French baseline, all 4,925 French rows independently decoded, and all 180 opaque bytes were preserved. This demonstrates stability across two consecutive no-op field-writer executions. It does not establish changed-text encoding or game compatibility.

Added `tools/french_package_framing_diagnostic.py` as a read-only next investigation. It verifies the extracted French payload against the known DataPC.forge resource slice, reports the embedded marker/length field in both endian interpretations, and records the 16-byte opaque tail without assigning undocumented semantics. No game data is modified or committed.


## Header-alignment correction — 2026-12-20

The initial candidate probe mislabelled the 4-byte value at candidate offset +8 as the class hash. The observed class hash `0x6E3C9C6F` is instead present at candidate offset +13, following a 4-byte unknown field and one flag byte. A plausible 33-byte pre-marker layout is therefore: 8-byte candidate ID, 4-byte unknown field, 1-byte flag candidate, 4-byte LocalizationPackage class hash, 4-byte language candidate, and 12 opaque/reserved bytes. Only the class-hash match is identified; the other semantics remain open.

Added a read-only `french_inner_header_alignment_audit.py` to validate that field alignment while preserving all unknown bytes and the 16-byte tail. No package framing or serializer behavior has been changed.


## French-only Forge prefix recurrence survey — 2026-12-20

Added `tools/french_forge_resource_prefix_survey.py`. It scans only French-named LocalizationPackage resources in `DataPC.forge` and `DataPC_extra.forge`, requiring the resource name to be immediately preceded by `FILEDATA`. It checks for the indexed marker in a bounded 4096-byte window after the known 444-byte resource header and reports recurrence of the 41-byte prefix pattern. No non-French localization resources are inspected and no files are modified.


## Cross-resource French prefix byte comparison — added

Added `tools/french_prefix_cross_resource_comparison.py`. It reads the prior French-only survey report and compares the three 41-byte windows and remaining prefix bytes across French resources, including hashes, common-prefix lengths, differing-byte counts, and class-hash byte-sequence offsets. It is read-only and does not infer field semantics.


## Shared byte-run analysis across French prefixes — added

Added `tools/french_prefix_shared_byte_runs.py` to identify common byte runs at equal or differing offsets across the French resources. It also reports occurrences of the known magic and class-hash signatures. This remains a read-only byte-level diagnostic.


## French resource-name anchor audit — added

Added a read-only diagnostic that aligns each French prefix on its exact resource-name bytes and compares nearby byte patterns and class-hash offsets. It tests the repeated 12-byte-before-name observation without assigning field semantics.


## Anchored byte-window analysis — added

Added a French-only, read-only diagnostic for the repeated class-hash anchors and adjacent byte windows. Candidate little-endian values are reported as raw interpretations only; semantics remain unassigned.


## French prefix Resource ID correlation and check correction

Updated the French-only survey to capture a candidate ID from the corresponding Forge resource header at byte offset 391. Updated the anchored-window audit to compare that candidate with the four-byte little-endian value following the `00 01` sequence, and corrected the pre-name hash test to compare exactly four bytes.


## French resource-name length validation — added

Added a read-only French-only check for the candidate 32-bit little-endian name-length field, with the preceding 32-bit value retained as unknown.


## Unknown u32 correlation — added

Extended the French-only survey to capture the unknown u32 preceding the validated name-length field, search for its exact bytes in the matching Forge resource header, and record the candidate embedded length after the marker. Added a read-only report tool; semantics remain unassigned.


### Latest French prefix correlation result

All three French resources show `unknown_u32 - candidate_embedded_length = 33`. The four unknown bytes did not occur as an exact byte sequence in their corresponding 444-byte Forge headers. Treat the constant delta as an observed invariant, not proof of the field's meaning or size scope.


## Candidate unknown-u32 scope audit added

Added a read-only diagnostic that compares the unknown value with the candidate 33-byte pre-marker region plus the embedded indexed-data length, while separately accounting for the intervening 8-byte marker/length pair. No field semantics are assigned.


### Important interpretation correction

The +33 relation remains valid as arithmetic across the three French samples, but it does not establish a 33-byte header. The unknown u32 is before the resource name; the interval from marker-33 to marker can overlap the resource-name bytes. A new read-only field-position audit reports this explicitly. Earlier wording suggesting a 33-byte pre-marker header is withdrawn.


## Anchored prefix layout audit added

A read-only tool now validates all repeatable byte anchors around the French resource names, including the resource ID against the matching Forge-header candidate. Unknown u32 and trailing bytes remain semantically unassigned/opaque.


## Prefix-only no-op field writer added

A read-only-source tool now field-regenerates the anchored prefix for each of the three French resources and requires exact byte identity. Unknown and opaque bytes remain preserved. This is not a full resource serializer or a changed-content test.


## Prefix-integrated full-package no-op test added

A read-only-source integration test now regenerates the French Subtitles prefix and appends the untouched original suffix, requiring complete package byte identity. No text or game resource changes are made.


## Fragment-reference inverse-encoder feasibility audit added

The next read-only diagnostic inventories the French fragment graph and verifies an inverse encoder against every token reference in the original French subtitle streams. No new fragments or changed text are generated.


## Arabic fragment capacity audit added

A read-only diagnostic estimates the number of new Arabic leaf fragments required and validates hypothetical fragment indices and text-token encodings against the observed French format. It does not modify any package.
