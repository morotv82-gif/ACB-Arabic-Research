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
