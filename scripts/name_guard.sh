#!/usr/bin/env bash
# Blocks commits and pushes that contain any blocked term (case-insensitive).
# The terms are never stored in this repo. They come from:
#   - $BLOCKED_TERMS (newline- or comma-separated), e.g. a CI secret, or
#   - ~/.config/kgd/blocked_terms (one term per line) on a developer machine.
#
# Usage:
#   name_guard.sh staged            check staged file contents and file names
#   name_guard.sh message <file>    check a commit message file
#   name_guard.sh history           check every commit: diffs, messages, file names
#   name_guard.sh tree              check all tracked files and names at HEAD
set -euo pipefail

load_terms() {
  local raw=""
  if [[ -n "${BLOCKED_TERMS:-}" ]]; then
    raw="${BLOCKED_TERMS//,/$'\n'}"
  elif [[ -f "$HOME/.config/kgd/blocked_terms" ]]; then
    raw="$(cat "$HOME/.config/kgd/blocked_terms")"
  fi
  TERMS=()
  while IFS= read -r t; do
    t="$(echo "$t" | tr -d '[:space:]')"
    [[ -n "$t" ]] && TERMS+=("$t")
  done <<< "$raw"
  if [[ ${#TERMS[@]} -eq 0 ]]; then
    echo "name-guard: no blocked terms configured (set BLOCKED_TERMS or ~/.config/kgd/blocked_terms). Failing closed." >&2
    exit 2
  fi
}

# Reads text on stdin; exits 1 if any term is found. Never prints the term itself.
scan() {
  local label="$1" text hits=0
  text="$(cat)"
  for t in "${TERMS[@]}"; do
    if grep -qiF -- "$t" <<< "$text"; then hits=1; fi
  done
  if [[ $hits -eq 1 ]]; then
    echo "name-guard: blocked term found in $label." >&2
    return 1
  fi
}

load_terms
mode="${1:-}"
status=0
case "$mode" in
  staged)
    git diff --cached --name-only --diff-filter=ACMR | scan "staged file names" || status=1
    while IFS= read -r f; do
      [[ -z "$f" ]] && continue
      git show ":$f" 2>/dev/null | scan "staged file: $f" || status=1
    done < <(git diff --cached --name-only --diff-filter=ACMR)
    ;;
  message)
    scan "commit message" < "$2" || status=1
    ;;
  history)
    git log --all --format='%H %an %ae %s%n%b' | scan "commit metadata or messages" || status=1
    git log --all -p --no-color | scan "a commit diff" || status=1
    git log --all --name-only --format='' | scan "a file name in history" || status=1
    git for-each-ref --format='%(refname)' | scan "a branch or tag name" || status=1
    ;;
  tree)
    git ls-files | scan "tracked file names" || status=1
    while IFS= read -r f; do
      [[ -f "$f" ]] && { scan "file: $f" < "$f" || status=1; }
    done < <(git ls-files)
    ;;
  *)
    echo "usage: name_guard.sh staged|message <file>|history|tree" >&2
    exit 2
    ;;
esac
exit $status
