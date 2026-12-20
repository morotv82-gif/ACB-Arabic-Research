# French fragment encoder research

Last updated: 2026-12-20

## Scope and constraints

This research uses only:
- `LocalizationPackage_French_Subtitles.bin`
- `LocalizationPackage_French_Subtitles.csv`

No other game-language package or extracted text is used. The tool is read-only with respect to both inputs. It writes only a diagnostic JSON report under the local working directory.

## Confirmed decoder baseline

The current French decoder reproduces all 4,925 CSV strings exactly across the four tables. The table-directory audit also reports matching IDs/order, monotonic end offsets, in-bounds text spans, and no text-span overlaps.

The decoder reports boundary overshoot for 1,806 entries, with a maximum of two bytes. This is consistent with the reference reader's loop, which continues until the consumed encoded-code count reaches or passes an entry end offset. It is not, by itself, evidence of corrupt strings.

## Reference writer assessment

The public `LocalizationPackage.cs` implementation in
[WildlandsToolkit](https://github.com/AlphaGlyph1371/WildlandsToolkit/blob/master/Wildlands.Formats/Text/LocalizationPackage.cs)
is useful as a format reference for fragment-index decoding and an example of writing indexed localization data.

Its writer is **not a lossless serializer for the Brotherhood French package**:
- it builds a new fragment table from individual characters and their frequencies;
- it converts the package strings into a dictionary and sorts by String ID;
- it creates new tables based on size limits;
- it regenerates entry directories, text offsets, and encoded text;
- its read model does not retain original table boundaries, original composite fragments, raw encoded entry bytes, or unexplained bytes/padding.

Therefore, do not use its `AddOrReplaceString` / `WriteIndexedData` as a drop-in round-trip implementation. Its algorithm is a reference to study, not proof of compatibility with this Brotherhood resource.

## New feasibility test

Run:

```bash
python "$HOME/ACB_AR_WORK/github/tools/french_encoder_feasibility.py"
```

The script:
1. rechecks that the French decoder agrees with the French CSV;
2. builds a map of existing one-character fragments;
3. checks whether every distinct character in the French subtitle text has an encodable one-character fragment;
4. selects an encodable fragment index for each character;
5. encodes each French string in memory using the reference index-code rules;
6. decodes those bytes in memory and compares the result with the original string;
7. reports encoded byte totals and whether each table's cumulative end offset would fit in an unsigned 16-bit field.

It does not write a package, modify offsets, change tables, or test game loading.

## Interpretation limits

A complete character-fragment pass would establish only that the current French character set can be represented using the existing fragment table and that the index-code encoder/decoder agree in memory. It would **not** establish:
- a lossless package serializer;
- preservation of original composite fragment usage or exact original bytes;
- correctness of rebuilt table layout in Brotherhood;
- acceptance by the Android recompilation;
- Arabic glyph coverage, shaping, RTL, or BiDi support.

The next engineering stage, if this feasibility test passes, is a separate package-layout reconstruction design that preserves the original String IDs and all understood/unknown regions. It must first be tested on a working copy and parsed back before any text replacement is considered.
