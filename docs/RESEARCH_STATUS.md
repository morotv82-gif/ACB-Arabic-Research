# Research status — Assassin's Creed Brotherhood Arabic localization

Last updated: 2026-12-20

## Current objective

Build a non-destructive Arabic localization workflow for the Android recompilation of Assassin's Creed Brotherhood. Keep original game files untouched; all experiments must use working copies or mod/VFS overlays.

## Confirmed observations

- The local game folder contains `DataPC.forge` and `DataPC_extra.forge`.
- The inspected `DataPC.forge` index contains named resources including `LocalizationPackage_English` and `LocalizationPackage_English_Subtitles`, plus several other language packages.
- No Arabic-named localization package was present in the inspected index listing. This does not prove that no Arabic-capable assets or hidden resources exist elsewhere.
- The `Resources` directory inspected so far contains language-specific `GameUpdate.*` files. These are updater/launcher strings, not the in-game dialogue and menu localization.
- A corrected extraction method was identified for the two English package resources: read payload at resource offset + 444, with payload length equal to index length - 4.
- A reference implementation for a Ubisoft-style `LocalizationPackage` format was found in WildlandsToolkit. Compatibility with Brotherhood is not yet proven.

## Parser findings — provisional

The current local parser produced:
- `LocalizationPackage_English`: 2 tables marked OK, 5 skipped.
- `LocalizationPackage_English_Subtitles`: 3 tables marked OK, 1 skipped.

Important: an OK table is only a structural parsing result, not proof that every string boundary or decoded sentence is correct. Some extracted text samples show joined or fragmented words. Preserve raw source data locally and treat extracted text as provisional.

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

- Never commit game archives, Forge files, APK/OBB files, extracted copyrighted assets, or full copyrighted game text.
- Keep those files only in the user's local Termux workspace.
- This repository may contain scripts, methodology notes, schemas, and small non-copyrighted diagnostic summaries only.
- Do not modify original game files. Prefer a mod/VFS overlay if the engine supports the target resource.

## Next technical milestones

1. Confirm the local workspace and parser files remain present without asking the user to repeat previous extraction work.
2. Review and harden the parser using the already generated local reports; do not assume the provisional OK tables are correct.
3. Establish a reliable parse/serialize round-trip on an unchanged package before editing any strings.
4. Identify the actual in-game resource path and whether the Android recompilation loads overrides from its mod/VFS directory.
5. Test Arabic shaping/RTL independently before attempting a full localization package.

## Current status

Research and extraction are exploratory. No Arabic translation package has been created, no game resource has been modified, and no successful in-game Arabic rendering has been demonstrated.
