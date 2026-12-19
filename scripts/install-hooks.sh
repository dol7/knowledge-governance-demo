#!/usr/bin/env bash
# Installs the local git hooks that run the name guard. Run once after cloning.
set -euo pipefail
root="$(git rev-parse --show-toplevel)"
hooks="$root/.git/hooks"
cat > "$hooks/pre-commit" <<'EOF'
#!/usr/bin/env bash
exec "$(git rev-parse --show-toplevel)/scripts/name_guard.sh" staged
EOF
cat > "$hooks/commit-msg" <<'EOF'
#!/usr/bin/env bash
exec "$(git rev-parse --show-toplevel)/scripts/name_guard.sh" message "$1"
EOF
cat > "$hooks/pre-push" <<'EOF'
#!/usr/bin/env bash
exec "$(git rev-parse --show-toplevel)/scripts/name_guard.sh" history
EOF
chmod +x "$hooks/pre-commit" "$hooks/commit-msg" "$hooks/pre-push" "$root/scripts/name_guard.sh"
echo "Hooks installed: pre-commit, commit-msg, pre-push."
