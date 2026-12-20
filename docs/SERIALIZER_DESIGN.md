# No-op serializer design gate

Status: design and inventory stage only; no serializer is implemented.

## Objective

Rebuild an unchanged copy of the French subtitle localization payload and prove that the result preserves all decoded strings, String IDs, table membership, and all raw bytes not intentionally regenerated. The original extracted payload remains immutable.

## Current evidence

- 4,925 French rows decode exactly to the French CSV.
- Existing one-character fragments encode all 109 distinct characters in those rows; in-memory character encode/decode has zero mismatches.
- A greedy partition estimate places the original four tables into seven UInt16-safe sub-tables while preserving row order and String IDs.
- This partition estimate is not evidence that the game accepts a changed table count.

## Inventory gate

Run the read-only inventory:

```bash
python "$HOME/ACB_AR_WORK/github/tools/french_package_layout_inventory.py"
```

The inventory identifies:
- indexed-data header and fragment-table extent;
- table-count and descriptor-array extent;
- each understood entry-directory extent;
- each declared encoded-text extent using the final EndOffset;
- decoder read extents separately, including any multi-byte token-boundary overshoot;
- all unclassified gaps and any overlaps between understood regions;
- SHA-256 hashes of the French payload and CSV for baseline identity.

Every unclassified gap must be treated as unknown data. It must not be dropped, zero-filled, or called padding without independent evidence.

## Serializer design constraints

1. Preserve the original payload and CSV as immutable baselines.
2. Work only on a separate copy under the local work directory.
3. Preserve package prefix/header bytes and every unknown byte range.
4. Preserve the original fragment table and fragment indexes for the first no-op test. Do not rebuild or reorder fragments.
5. Preserve every original String ID and its original table membership for the first no-op test. Do not apply the proposed seven-subtable layout yet.
6. Preserve raw encoded text bytes and directory values wherever no field must change.
7. Do not infer that all bytes between recognized regions are disposable.
8. Do not write a new package until the inventory has been reviewed and a complete byte-ownership map exists.

## Required validation stages

### Stage A — parse-only inventory
<COMPLETED 2026-12-20>
The latest inventory reports:
- 4,925/4,925 French strings matching the CSV;
- 3,111 fragments and 4 tables;
- zero overlaps between declared understood regions;
- one unclassified tail region of 16 bytes;
- Table 1 has a one-byte decoder read overshoot, but its declared text span ends exactly where Table 2's declared span begins.

The inventory now distinguishes declared EndOffset spans from physical decoder read extents. The 16-byte tail remains unknown and must be preserved byte-for-byte.

### Stage B — exact no-op copy
Run `tools/french_noop_copy_test.py`. It creates `$HOME/ACB_AR_WORK/roundtrip_tests/french_noop_copy.bin` as a separate byte-for-byte copy and verifies identical length and SHA-256. This validates the local copy/verification pipeline only; it does not validate a serializer.

### Stage C — parse/serialize/parse
Only after the byte-ownership map is reviewed, implement a serializer that writes to a new output path. Parse the output again and compare:
- all header fields and unknown bytes;
- fragment table entries and order;
- table count/order and descriptors;
- entry counts, String IDs, and table membership;
- decoded French text for all 4,925 rows;
- raw unknown/gap regions;
- bounds, overlap, and offset validity.

### Stage D — stability
Run a second parse/serialize cycle. Require byte-identical output or document every noncanonical difference and prove that no semantic or unknown data was lost.

## Deferred work

- Do not split the four original tables during the first no-op round-trip.
- Do not insert Arabic or change French text.
- Do not modify APK, OBB, Forge resources, or installed game files.
- Do not claim game compatibility until a separately controlled in-game test succeeds.
- Arabic font coverage, shaping, RTL, and BiDi remain separate later gates.


## Stage B result — exact copy verified

Completed on 2026-12-20:
- Source and copy are both 140,554 bytes.
- Both SHA-256 values are `fd2ac8e0bd756a9f37b5ab15d427cdaee8909da6d420bee75872f758ab84d3c0`.
- Status: `EXACT_COPY_VERIFIED`.

This proves byte-for-byte copying only. It is not a serializer test.

## Byte-ownership map — next gate

Added `tools/french_byte_ownership_map.py`. It consumes the latest French layout inventory, verifies the source SHA-256, and creates a run-length interval map assigning every package byte exactly once. The package prefix and all unclassified indexed bytes are explicitly marked unknown/preserve and include their exact bytes and hashes. Decoder read overshoots are recorded as read aliases, not as ownership claims.

Run the layout inventory first, then the ownership map. A complete map is a prerequisite for serializer design; it still does not prove a serializer or game compatibility.


## Stage C prerequisite — byte ownership map

Completed on 2026-12-20:
- `BYTE_OWNERSHIP_MAP_COMPLETE`.
- 12 contiguous segments: 10 understood and 2 unknown-preserve.
- All 140,554 package bytes are assigned exactly once.
- Unknown-preserve data totals 180 bytes: the 164-byte package prefix and 16-byte indexed-data tail.
- Table 1's one-byte decoder overshoot remains a diagnostic read alias, not an ownership overlap.

The formal layout and writer invariants are recorded in `docs/FRENCH_BYTE_OWNERSHIP_SPEC.md`.

**Next:** implement only a no-op parse/serialize/parse prototype against the immutable French baseline. It must retain raw slices and metadata, preserve the four original tables and fragment order, and write to a new output path. No text replacement, table splitting, or Arabic insertion is allowed in this stage.


## Stage C0 — segment-preserving reassembly prototype

Added `tools/french_segment_reassembly.py`.

This is an intermediate engineering gate, deliberately not called a full serializer:
- validates immutable French baseline size/SHA-256;
- validates the current French inventory and complete byte-ownership map;
- verifies every ownership segment's bounds, length, and SHA-256;
- concatenates the original raw segments in exact offset order;
- writes a separate output under `roundtrip_tests/`;
- reparses the output with the French decoder and checks all 4,925 French IDs/texts against the French CSV;
- separately verifies the opaque prefix and unknown tail remain byte-identical.

Run after pulling:
```bash
bash "$HOME/ACB_AR_WORK/github/tools/termux_bridge.sh" pull
python "$HOME/ACB_AR_WORK/github/tools/french_package_layout_inventory.py"
python "$HOME/ACB_AR_WORK/github/tools/french_byte_ownership_map.py"
python "$HOME/ACB_AR_WORK/github/tools/french_segment_reassembly.py"
```

Expected success marker: `SEGMENT_REASSEMBLY_VERIFIED`.

Important limitation: this prototype emits original raw byte slices; it does not regenerate metadata fields, fragment entries, descriptors, entry directories, or encoded text. A passing result validates the segment model and parse-after-reassembly path only. The next implementation step after this passes is a field-level parser model with retained raw slices, followed by a genuine no-op field writer and stability test.


## Stage C1 — field-level parser model added

Added `tools/french_field_model.py`.

The parser model:
- verifies the immutable French source SHA-256 and the latest inventory/ownership reports;
- parses the indexed header, all 3,111 raw fragment records, table count, four descriptors, and each entry directory;
- retains original raw slices in memory and records exact offsets, lengths, raw hashes, and decoded field values;
- verifies all 4,925 French String IDs and decoded strings against the French CSV;
- verifies every ownership segment's raw bytes against its recorded SHA-256;
- records the Table 1 final decoder overshoot separately from its declared text length;
- writes only a JSON manifest to `extracted/french_field_model.json`.

It does not write a binary package and does not regenerate any field. A passing parser-model audit is not a serializer test. The next gate is to inspect the emitted field model and independently validate its descriptor, directory, and offset invariants before implementing a no-op field writer.


## Stage C2 — independent field-model invariant audit added

Added `tools/french_field_model_audit.py`.

This read-only audit independently reconciles the field-model manifest against the immutable French source bytes. It checks:
- indexed header, fragment records, table count, and raw descriptor bytes;
- descriptor fields and absolute offsets;
- each entry-directory header and record against its raw bytes;
- every String ID using `first_id + id_offset`, uniqueness, and table ordering;
- EndOffset monotonicity, declared text bounds, and decoder overshoot arithmetic;
- raw hashes for fragment, directory, and declared text regions;
- all 4,925 French strings by independently decoding the source and comparing with the French CSV;
- all 12 byte-ownership intervals, including the 180 opaque/unknown-preserve bytes, for exact coverage and SHA-256.

Run after pulling:
```bash
bash "$HOME/ACB_AR_WORK/github/tools/termux_bridge.sh" pull
python "$HOME/ACB_AR_WORK/github/tools/french_field_model_audit.py"
```

Expected success marker: `FIELD_MODEL_AUDIT_PASSED`.

This is an independent read-only consistency gate, not a serializer. A pass will support moving to a carefully constrained no-op field-writer design; it will not itself justify writing or replacing a Forge resource.


## Stage C3 — first field-regenerated no-op writer added

Added `tools/french_noop_field_writer.py`.

Unlike the segment reassembly prototype, this writer regenerates the binary encodings for:
- indexed-data header fields;
- all fragment records in their original order;
- table count;
- the four table descriptors;
- all four entry directories, including each `first_id + id_offset` relationship.

It preserves the opaque 164-byte package prefix, all four encoded text spans, and the opaque 16-byte indexed tail byte-for-byte. Every output byte must be assigned exactly once; overlapping or unassigned output ranges are fatal. Before writing the candidate, the tool reparses it, independently decodes all French rows against the French CSV, and requires the final candidate to be byte-identical to the immutable source.

Run after pulling:
```bash
bash "$HOME/ACB_AR_WORK/github/tools/termux_bridge.sh" pull
python "$HOME/ACB_AR_WORK/github/tools/french_noop_field_writer.py"
```

Expected success marker: `FIELD_NOOP_WRITE_VERIFIED`.

Output:
`$HOME/ACB_AR_WORK/roundtrip_tests/french_noop_field_writer.bin`

Report:
`$HOME/ACB_AR_WORK/roundtrip_tests/french_noop_field_writer.json`

This is the first field-regenerated writer test, but it remains a no-op preservation test. It does not rewrite encoded text, create new fragments, alter table counts, modify Forge, or prove game compatibility. Do not proceed to text replacement until this stage passes and its output is independently audited.


### Writer correction — opaque prefix ownership alias

The first Termux run stopped before serialization because the 164-byte package prefix was emitted as one framing unit and then assigned a second time through the ownership map's opaque-prefix segment. This was a writer bookkeeping overlap, not a source-file overlap. The writer now verifies that the opaque-prefix ownership subrange is already present byte-for-byte and counts it as preserved without assigning it twice; the separate 16-byte opaque tail is still written as its own range. The writer must be pulled and rerun before any success claim.


## Stage C3 execution result — field no-op writer passed

The user's Termux run returned `FIELD_NOOP_WRITE_VERIFIED`:
- source/output size: 140,554 / 140,554 bytes;
- source and output SHA-256 both equal the immutable baseline;
- `BYTE_IDENTICAL_TO_SOURCE: True`;
- indexed header, fragment records, table count, descriptors, and four entry directories regenerated;
- 180 opaque bytes across two ranges preserved;
- all 4,925 French rows independently decoded and matched the French CSV.

This validates the first field-regenerated no-op pass. It does not validate changed text, Forge replacement, or in-game compatibility.

The writer now accepts `--input` and `--output` so a second serialization can consume the first output instead of always reading the baseline path. The input must still match the audited baseline SHA-256, and the output must be a distinct path. Stability command:

```bash
python "$HOME/ACB_AR_WORK/github/tools/french_noop_field_writer.py" \
  --input "$HOME/ACB_AR_WORK/roundtrip_tests/french_noop_field_writer.bin" \
  --output "$HOME/ACB_AR_WORK/roundtrip_tests/french_noop_field_writer_cycle2.bin"
```

The second output must also be byte-identical to the first output and baseline. This is the next gate; do not claim Stage D complete until the second run succeeds.


## Stage D result — two-cycle no-op stability passed

The user ran the field writer with the first output as its input and a separate cycle-2 output path. The run returned `FIELD_NOOP_WRITE_VERIFIED` with:
- input and output both 140,554 bytes;
- both SHA-256 values equal to the immutable French baseline;
- `BYTE_IDENTICAL_TO_SOURCE: True`;
- 4,925 French rows independently decoded;
- 180 opaque bytes across two ranges preserved.

This demonstrates that the current no-op field writer is stable across two consecutive executions on the unchanged French baseline. It is still not a changed-text serializer test.

### Next framing investigation

Added `tools/french_package_framing_diagnostic.py`, a read-only check that compares the extracted French payload against the known DataPC.forge resource slice at the recorded resource offset and 444-byte resource-header boundary. It reports the embedded marker/length bytes, both endian interpretations, and the 16-byte unknown tail. It deliberately does not infer undocumented length semantics or modify any input.

Run:

```bash
bash "$HOME/ACB_AR_WORK/github/tools/termux_bridge.sh" pull
python "$HOME/ACB_AR_WORK/github/tools/french_package_framing_diagnostic.py"
```

Expected checks include exact Forge-slice equality and preservation of the known 16-byte opaque tail. The JSON report is local under `extracted/`; do not upload raw resource/header bytes or game assets to GitHub.


## Reference-reader comparison and candidate inner-header probe

A source review of the public WildlandsToolkit `LocalizationPackage.cs` shows a related-game reader that:
- expects a 33-byte pre-marker localization header;
- reads the marker followed by a signed 32-bit little-endian indexed-data length;
- reads exactly that many indexed bytes;
- rejects any remaining bytes after the declared indexed data.

This is useful comparative evidence, not proof that Assassin's Creed Brotherhood uses the identical outer framing or class layout. The extracted Brotherhood payload's marker is at offset 156, not 33, and its declared little-endian length leaves 16 physical bytes after the declared indexed region.

Added `tools/french_inner_header_probe.py` as a read-only test. It examines a candidate 41-byte inner header beginning at `marker_offset - 33` (currently candidate offset 123), decodes candidate ID/class/flag/type/language/reserved/marker/length fields, compares the candidate class hash with the related-game reference hash, and reports both the leading 123-byte opaque prefix and trailing bytes. No unknown field is assigned semantics by this probe.

Run:

```bash
bash "$HOME/ACB_AR_WORK/github/tools/termux_bridge.sh" pull
python "$HOME/ACB_AR_WORK/github/tools/french_inner_header_probe.py"
```

Do not change the embedded length, remove the tail, or use the related-game writer until this candidate-header test and a Brotherhood-specific framing explanation are established.


## Correction: alternate inner-header field alignment

The first `french_inner_header_probe.py` decoded the 4-byte value at candidate offset +8 as the class hash and reported a mismatch. That field assignment was incorrect.

Re-examining the values printed by that same probe:
- candidate header starts at payload offset 123;
- the 4-byte value at +8 is `0x6CE0EE01` and remains unknown;
- the byte at +12 is `0x17` (23);
- the 4-byte value at +13 is `0x6E3C9C6F`, exactly the known `LocalizationPackage` class hash;
- the language candidate at +17 is `1`;
- 12 bytes remain before the marker at offset 156.

This yields a plausible 33-byte pre-marker alignment:
`u64 candidate ID | u32 unknown | u8 flag candidate | u32 LocalizationPackage class hash | u32 language candidate | 12 opaque/reserved bytes`.

This is stronger evidence that the marker is preceded by a 33-byte LocalizationPackage-like header, but only the class-hash match is positively identified. The unknown 4-byte field, flag semantics, language mapping, and 12-byte field semantics remain unconfirmed.

Added `tools/french_inner_header_alignment_audit.py` to test this alignment read-only. It requires the class hash at +13 to equal `0x6E3C9C6F`, reports the unknown field without naming it, and preserves the 16-byte trailing region as opaque. Run:

```bash
bash "$HOME/ACB_AR_WORK/github/tools/termux_bridge.sh" pull
python "$HOME/ACB_AR_WORK/github/tools/french_inner_header_alignment_audit.py"
```

Do not alter the unknown +8 field, the 12 bytes before the marker, the embedded length, or the 16-byte tail.


## French-only Forge prefix recurrence survey

Added `tools/french_forge_resource_prefix_survey.py` as a read-only follow-up to the 123-byte prefix investigation. It scans only `DataPC.forge` and `DataPC_extra.forge` for the literal resource-name prefix `LocalizationPackage_French`, and accepts a candidate only when the name is immediately preceded by `FILEDATA`.

For each candidate it reads the known 444-byte resource header, searches only the first 4096 bytes after that header for the indexed marker, and reports:
- candidate resource offset and French resource name;
- marker offset relative to payload start;
- total prefix length before the marker;
- whether the 8-byte magic appears at prefix offsets 0 and 41;
- whether the known class hash appears at prefix offset 82;
- whether the first 15 bytes at offsets 0 and 41 match.

This is a recurrence survey, not a decoder. A marker found in the bounded search window is not proof of the resource's complete extent. The scan does not inspect or compare non-French localization resources, does not assign semantics to the repeated 41-byte blocks, and does not modify Forge files.

Run:
```bash
bash "$HOME/ACB_AR_WORK/github/tools/termux_bridge.sh" pull
python "$HOME/ACB_AR_WORK/github/tools/french_forge_resource_prefix_survey.py"
```


## Cross-resource French prefix byte comparison

The first survey found three French-named resources with an indexed marker. Their prefix lengths differ (156, 178, and 150 bytes), while the first 15 bytes of the first two 41-byte windows match within each resource. The class-hash candidate at prefix offset 82 was present only in the subtitle resource at that exact offset.

Added `tools/french_prefix_cross_resource_comparison.py`. It consumes the survey JSON and compares the three 41-byte windows and the remainder after byte 123 across French resources. It reports exact hashes, common prefixes/suffixes, byte differences, and all occurrences of the known class-hash byte sequence within each prefix. It is byte-level evidence only; it does not decode text or infer field semantics.

Run after the survey:
```bash
python "$HOME/ACB_AR_WORK/github/tools/french_prefix_cross_resource_comparison.py"
```


## Shared byte-run analysis across French prefixes

Added `tools/french_prefix_shared_byte_runs.py`. It reads the French-only Forge survey report and computes:
- contiguous runs identical at the same absolute prefix offsets across all French resources;
- longest shared contiguous run for each resource pair, allowing different offsets;
- longest contiguous sequence found somewhere in every resource;
- all occurrences of the known magic and class-hash byte signatures.

The output is raw byte evidence only. It does not decode text, assign field meanings, or alter files.

Run:
```bash
python "$HOME/ACB_AR_WORK/github/tools/french_prefix_shared_byte_runs.py"
```


## French resource-name anchor audit

Added `tools/french_prefix_name_anchor_audit.py`. It locates each exact French resource name in the surveyed prefix, measures the name start/end, reports all class-hash and magic offsets relative to the name, and captures nearby bytes. It explicitly tests whether the class hash occurs 12 bytes before the name across all three French resources.

Run:
```bash
python "$HOME/ACB_AR_WORK/github/tools/french_prefix_name_anchor_audit.py"
```


## Anchored byte-window analysis

Added `tools/french_prefix_anchored_field_windows.py`. It extracts candidate byte windows at the observed anchors: 12 bytes before each French resource name, six bytes after the name, the second class hash, and bytes following it. It prints raw bytes and candidate little-endian interpretations strictly as diagnostics, without assigning meanings.

Run:
```bash
python "$HOME/ACB_AR_WORK/github/tools/french_prefix_anchored_field_windows.py"
```


## French prefix Resource ID correlation and anchor-check correction

The French Forge survey now records candidate Resource ID bytes at offset 391 of each 444-byte Forge resource header. The anchored-window tool compares the four bytes immediately after the `00 01` name suffix against that header candidate, interpreted little-endian. It also fixes the pre-name Class Hash check to compare the first four bytes of the 12-byte window, rather than comparing all 12 bytes to a four-byte hash.

Rerun both tools in this order so the survey JSON contains the new header fields:
```bash
python "$HOME/ACB_AR_WORK/github/tools/french_forge_resource_prefix_survey.py"
python "$HOME/ACB_AR_WORK/github/tools/french_prefix_anchored_field_windows.py"
```


## French resource-name length validation

Added `tools/french_prefix_name_length_validation.py`. It validates the candidate u32 little-endian field immediately before each exact French resource name against the ASCII byte length of that name. It also records the preceding u32 as unknown, without assigning semantics.

Run:
```bash
python "$HOME/ACB_AR_WORK/github/tools/french_prefix_name_length_validation.py"
```


## Unknown u32 before the French resource-name length

The French-only Forge survey now captures the four bytes immediately before the validated name-length field, searches for those exact bytes inside the corresponding 444-byte Forge resource header, and records the candidate little-endian value immediately after the package marker. Added `tools/french_prefix_unknown_u32_correlation.py` to report the correlations without assigning semantics.

Run:
```bash
python "$HOME/ACB_AR_WORK/github/tools/french_forge_resource_prefix_survey.py"
python "$HOME/ACB_AR_WORK/github/tools/french_prefix_unknown_u32_correlation.py"
```


### Observed constant delta for the unknown u32

The three French resources produced the same arithmetic relation:
`unknown_u32 - candidate_embedded_length = 33`.
The correlation tool now explicitly reports whether this delta is constant across all three resources. This is an observed invariant in the sampled French resources only; it does not establish the field's semantic name or scope. Exact byte matches inside the corresponding 444-byte Forge headers were absent in all three samples.


### Candidate scope audit for the unknown u32

Added `tools/french_prefix_length_scope_audit.py`. It lays out, for each of the three French resources, the candidate 33-byte pre-marker region, the 8-byte marker/length pair, and the declared indexed-data range. It tests whether the unknown u32 equals the arithmetic sum of the candidate 33-byte region and indexed-data length, and reports the physical span difference separately.

Run:
```bash
python "$HOME/ACB_AR_WORK/github/tools/french_prefix_length_scope_audit.py"
```

This is an offset/accounting audit only. It does not establish that the unknown u32 is formally a length field or that the inferred 33-byte region is the true object boundary.


### Clarification: +33 is arithmetic, not a proven 33-byte header

The observed invariant `unknown_u32 = embedded_indexed_length + 33` is confirmed in the three sampled French resources. It must not be interpreted as evidence of a standalone 33-byte header. The unknown u32 is located before the resource name, whereas the positional interval `marker_offset - 33 .. marker_offset` can overlap the resource-name bytes. Added `tools/french_prefix_field_position_audit.py` to report the exact offsets and overlaps. Treat the earlier 33-byte "candidate header" wording as withdrawn; it was an arithmetic decomposition, not a demonstrated object boundary.


### Anchored prefix layout audit

Added `tools/french_prefix_anchored_layout_audit.py`. It validates the repeated byte anchors around each French resource name: 4-byte pre-name hash candidate, unknown u32, name-length u32, ASCII resource name, two-byte `0001` pattern, resource-ID candidate, and post-ID hash candidate. The resource ID must exactly match the corresponding 444-byte Forge-header candidate. Bytes after the second hash through the marker are reported as opaque. No semantic meaning is assigned to the unknown u32 or the two-byte pattern.

Run:
```bash
python "$HOME/ACB_AR_WORK/github/tools/french_prefix_anchored_layout_audit.py"
```


### Prefix-only field-regenerated no-op writer

Added `tools/french_prefix_noop_field_writer.py`. It uses the validated anchored audit to reconstruct each of the three French resource prefixes from fields: preserve leading bytes, unknown u32, the observed two-byte pattern, and opaque trailing bytes; regenerate the pre-name Class Hash, ASCII name length, and post-ID Class Hash; source the resource ID from the corresponding Forge-header candidate. It requires byte-for-byte identity and writes only a JSON report under `roundtrip_tests`.

Run:
```bash
python "$HOME/ACB_AR_WORK/github/tools/french_prefix_noop_field_writer.py"
```

This is prefix-only no-op validation. It does not rebuild indexed payloads or complete Forge resources, and it does not establish support for changed names/IDs or game acceptance.


### Prefix-integrated full French Subtitles no-op

Added `tools/french_package_prefix_integrated_noop.py`. It independently regenerates the French Subtitles prefix from validated anchored fields, verifies that the survey prefix matches the extracted BIN, appends the original suffix beginning at the indexed marker, and requires full-package byte identity. It writes a test BIN and JSON report under `roundtrip_tests`.

Run:
```bash
python "$HOME/ACB_AR_WORK/github/tools/french_package_prefix_integrated_noop.py"
```

This integrates the prefix with an unchanged suffix only. It does not rewrite indexed data, change strings, rebuild the Forge resource, or establish game acceptance.


### Fragment-reference inverse-encoder feasibility audit

Added `tools/french_fragment_encoder_feasibility.py`. It reads only the French Subtitles BIN and French CSV, inventories leaf codepoint records and composite fragment records, walks the encoded token streams for all four tables, and validates a derived inverse encoder against every original token byte sequence. It reports fragment graph counts, Unicode leaf coverage, token-reference frequency, and one-/two-byte/signed-16 reference forms.

Run:
```bash
python "$HOME/ACB_AR_WORK/github/tools/french_fragment_encoder_feasibility.py"
```

This is read-only. It does not add Arabic fragments, encode replacement text, change directories, or serialize a modified package. Passing proves only that the inverse index-code mapping reproduces observed French token references.


### Arabic fragment capacity audit

Added `tools/arabic_fragment_capacity_audit.py`. It uses an explicit initial Arabic repertoire (core letters, regional letters, optional diacritics, common punctuation, Arabic-Indic digits, tatweel, ZWJ and ZWNJ), checks which characters already exist as single-character fragments, and hypothetically assigns new leaf-record indices to missing characters. It validates UInt16 storage, fragment-count bounds, and inverse token encoding for each proposed index.

Run:
```bash
python "$HOME/ACB_AR_WORK/github/tools/arabic_fragment_capacity_audit.py"
```

Read-only: no fragment records are appended and no package is written. Passing establishes structural capacity only, not glyph coverage, shaping, BiDi, RTL, or in-game rendering.
