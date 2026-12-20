#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

REPO_DIR="${HOME}/ACB_AR_WORK/github"
WORK_DIR="${HOME}/ACB_AR_WORK"
REPORT_DIR="${WORK_DIR}/extracted"
REMOTE="origin"
BRANCH="main"

usage() {
  echo "Usage: bash $0 {pull|push-reports}"
}

if [[ ! -d "${REPO_DIR}/.git" ]]; then
  echo "Repository not found at: ${REPO_DIR}"
  echo "Clone it first using the README instructions."
  exit 1
fi

cd "${REPO_DIR}"

case "${1:-}" in
  pull)
    git pull --ff-only "${REMOTE}" "${BRANCH}"
    echo "Updated repository: ${REPO_DIR}"
    ;;
  push-reports)
    if [[ ! -d "${REPORT_DIR}" ]]; then
      echo "No extracted reports folder found: ${REPORT_DIR}"
      exit 1
    fi

    mkdir -p reports/latest
    shopt -s nullglob
    report_files=( "${REPORT_DIR}"/*_report.json )
    if (( ${#report_files[@]} == 0 )); then
      echo "No *_report.json files found. Nothing to upload."
      exit 0
    fi

    for file in "${report_files[@]}"; do
      cp -- "${file}" reports/latest/
    done

    git add reports/latest/*.json
    if git diff --cached --quiet; then
      echo "Reports are unchanged; nothing to commit."
      exit 0
    fi

    git -c user.name="Termux Report Sync" -c user.email="termux-sync@users.noreply.github.com" \
      commit -m "Sync latest local parser reports"
    git push "${REMOTE}" "${BRANCH}"
    echo "Parser reports pushed successfully."
    ;;
  *)
    usage
    exit 2
    ;;
esac
