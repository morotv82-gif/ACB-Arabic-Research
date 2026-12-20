# ACB Arabic Research — Termux Bridge

This repository contains tooling and small diagnostic reports only for the Assassin's Creed Brotherhood Arabic-localization research.

## Safety rules
- Do not upload game archives, Forge files, APKs, extracted game assets, or copyrighted game text.
- Keep the original game files and working project in Termux.
- The bridge copies only JSON parser reports from `$HOME/ACB_AR_WORK/extracted/`.
- Never put GitHub tokens or passwords in scripts or repository files.

## First-time setup in Termux

```bash
pkg update -y
pkg install -y git
mkdir -p "$HOME/ACB_AR_WORK"
git clone https://github.com/morotv82-gif/ACB-Arabic-Research.git "$HOME/ACB_AR_WORK/github"
bash "$HOME/ACB_AR_WORK/github/tools/termux_bridge.sh" pull
```

## Commands
- `pull`: download the latest scripts and notes from GitHub.
- `push-reports`: copy only `*_report.json` files from the local extracted folder, then commit and push them.

Before `push-reports`, authenticate in Termux. Recommended: install GitHub CLI with `pkg install gh`, then run `gh auth login` and follow its browser/device-code flow. Do not share your token in ChatGPT.

This is not remote shell access: ChatGPT can update repository files, and Termux can pull and run them, but ChatGPT cannot directly type into or execute commands in your Termux session.


## Active localization source

French is the sole source language for this project. English package files and English/French comparison workflows are retired and must not be used.

After pulling the latest scripts, run the read-only French subtitle audit:

```bash
python "$HOME/ACB_AR_WORK/github/tools/french_subtitle_audit.py"
```

The audit reads only:
- `$HOME/ACB_AR_WORK/extracted/LocalizationPackage_French_Subtitles.csv`
- `$HOME/ACB_AR_WORK/source_corrected/LocalizationPackage_French_Subtitles.bin`

It writes `french_subtitle_quality_report.json` into the local extracted folder. It does not modify either input.
