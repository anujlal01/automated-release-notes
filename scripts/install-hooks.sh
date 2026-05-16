#!/bin/bash

# ── install-hooks.sh ──────────────────────────────────────────────────────────
# Installs the commit-msg hook into one or more repositories.
#
# Usage:
#   bash scripts/install-hooks.sh                    # installs into REPO_1/2/3
#   bash scripts/install-hooks.sh /path/to/repo      # installs into specific repo

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOOK_SOURCE="$SCRIPT_DIR/../git-hooks/commit-msg"
HOOK_NAME="commit-msg"

if [ ! -f "$HOOK_SOURCE" ]; then
    echo "❌ Hook source not found: $HOOK_SOURCE"
    exit 1
fi

install_hook() {
    local REPO_PATH="$1"

    if [ ! -d "$REPO_PATH/.git" ]; then
        echo "⚠️  Not a git repo: $REPO_PATH — skipping"
        return 1
    fi

    local HOOKS_DIR="$REPO_PATH/.git/hooks"
    local HOOK_DEST="$HOOKS_DIR/$HOOK_NAME"

    if [ -f "$HOOK_DEST" ]; then
        cp "$HOOK_DEST" "$HOOK_DEST.backup.$(date +%Y%m%d%H%M%S)"
        echo "   📦 Backed up existing hook"
    fi

    cp "$HOOK_SOURCE" "$HOOK_DEST"
    chmod +x "$HOOK_DEST"
    echo "✅ Hook installed: $REPO_PATH"
    return 0
}

INSTALLED=0
FAILED=0

if [ -n "$1" ]; then
    install_hook "$1" && ((INSTALLED++)) || ((FAILED++))
else
    for i in 1 2 3; do
        REPO_VAR="REPO_$i"
        REPO_PATH="${!REPO_VAR}"
        if [ -n "$REPO_PATH" ]; then
            echo "Installing into REPO_$i: $REPO_PATH"
            install_hook "$REPO_PATH" && ((INSTALLED++)) || ((FAILED++))
        fi
    done

    if [ -d ".git" ] && [ -z "$REPO_1" ]; then
        echo "Installing into current directory: $(pwd)"
        install_hook "$(pwd)" && ((INSTALLED++)) || ((FAILED++))
    fi
fi

echo ""
echo "=== Hook Installation Complete ==="
echo "Installed: $INSTALLED"
echo "Failed:    $FAILED"

if [ $INSTALLED -gt 0 ]; then
    echo ""
    echo "Test it:"
    echo "  cd /path/to/repo"
    echo "  git commit -m 'this has no jira'     # should FAIL"
    echo "  git commit -m 'UPS-123: proper msg'  # should PASS"
fi

exit $FAILED
