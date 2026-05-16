#!/bin/bash

# ── verify-hooks.sh ───────────────────────────────────────────────────────────
# Verifies the commit-msg hook is installed and up to date in all repos.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOOK_SOURCE="$SCRIPT_DIR/../git-hooks/commit-msg"
ALL_OK=true

check_repo() {
    local REPO_PATH="$1"
    local REPO_NAME="$2"
    local HOOK_PATH="$REPO_PATH/.git/hooks/commit-msg"

    if [ ! -f "$HOOK_PATH" ]; then
        echo "❌ $REPO_NAME: hook NOT installed"
        ALL_OK=false
        return
    fi

    if ! diff -q "$HOOK_SOURCE" "$HOOK_PATH" > /dev/null 2>&1; then
        echo "⚠️  $REPO_NAME: hook installed but OUTDATED — run install-hooks.sh"
        ALL_OK=false
        return
    fi

    echo "✅ $REPO_NAME: hook installed and up to date"
}

echo "=== Checking commit-msg hooks ==="
echo ""

for i in 1 2 3; do
    REPO_VAR="REPO_$i"
    REPO_PATH="${!REPO_VAR}"
    if [ -n "$REPO_PATH" ]; then
        check_repo "$REPO_PATH" "REPO_$i ($REPO_PATH)"
    fi
done

echo ""
if [ "$ALL_OK" = true ]; then
    echo "All repos have up-to-date hooks ✅"
    exit 0
else
    echo "Some repos need attention — run: bash scripts/install-hooks.sh"
    exit 1
fi
