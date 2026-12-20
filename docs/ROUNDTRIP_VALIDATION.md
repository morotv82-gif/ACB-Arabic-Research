# LocalizationPackage round-trip validation plan

Status: design only; no serializer is implemented or validated yet.

## Purpose

Before changing any game strings, prove that an unchanged Brotherhood localization resource can be parsed and serialized without semantic or structural loss.

## Non-destructive test sequence

1. Read a corrected local package copy from the user's workspace.
2. Preserve the original byte-for-byte as the immutable baseline.
3. Parse the package into an intermediate representation while retaining:
   - package header and unknown fields;
   - fragment table in original order;
   - table descriptors and offsets;
   - entry IDs and deltas;
   - raw encoded text bytes and per-entry boundaries;
   - any padding or trailing bytes not understood by the parser.
4. Serialize the intermediate representation without changing any strings or IDs.
5. Parse the serialized output again.
6. Compare both semantic and binary properties.

## Required pass criteria

A round-trip is not accepted merely because the output file opens or has a similar size.

The following must pass:

- Package identity/header fields that are understood remain unchanged.
- Unknown/reserved bytes are preserved exactly unless their function is proven.
- Table count and table ordering remain unchanged.
- Every original String ID is preserved exactly and in the same table.
- Every string's decoded Unicode value is identical before and after serialization.
- Fragment references resolve without cycles or out-of-range indexes.
- Every table's text and entry ranges remain within the package.
- No offsets overlap invalid regions or point into unrelated structures.
- Re-serializing the parsed output a second time produces a stable result (idempotence), or any documented noncanonical differences are fully explained.

## Binary comparison policy

Prefer exact byte equality for a no-op round-trip. If the format legitimately permits canonical reordering or regenerated offsets, require:
- exact semantic equality for all IDs and strings;
- exact preservation of unknown fields;
- a documented explanation for every differing byte range.

Do not waive mismatches simply because the game might still load the file.

## Handling malformed or uncertain tables

- Keep malformed tables read-only and preserve their raw byte ranges.
- Do not guess entry counts or repair offsets automatically.
- Repair one table at a time only after its boundaries are independently established.
- Keep the original String IDs; never renumber to make a table parse.
- Record each repair as a separate, reviewable transformation.

## Arabic-specific tests come later

Only after the no-op round-trip passes should text replacement be attempted. Arabic tests must separately verify:
- UTF-8/UTF-16 or other actual package encoding constraints;
- glyph coverage;
- contextual Arabic shaping;
- right-to-left paragraph direction;
- bidirectional ordering for embedded Latin words, digits, and punctuation;
- rendering in the actual Android game build.

## Current limitations

The existing extraction results are provisional. Some strings appear joined or fragmented, and several tables were skipped. The current parser is not yet a validated serializer. No game package should be rebuilt or installed from it at this stage.
