"""
release_pipeline.py

Part 5: Main pipeline orchestrator.

Ties together:
  - Git hook verification (Part 1)
  - Jira ticket collection (Part 2)
  - Jenkins results (Part 3)
  - Release notes generation (Part 4)
  - Git commit + push of release notes

Usage:
  export RELEASE_VERSION="17.x"
  export JIRA_PROJECT_KEY="UPS"
  export JIRA_BASE_URL="https://yourco.atlassian.net"
  export JIRA_EMAIL="you@company.com"
  export JIRA_API_TOKEN="your_token"
  export JENKINS_BASE_URL="https://jenkins.yourco.com"
  export JENKINS_USER="your_user"
  export JENKINS_API_TOKEN="your_token"
  export GITHUB_TOKEN="ghp_..."
  export GITHUB_ORG="your_org"
  export REPO_1="repo-name-1"
  export REPO_2="repo-name-2"
  export REPO_3="repo-name-3"
  export JENKINS_JOB_REPO_1="perf-tests-repo1"
  export JENKINS_JOB_REPO_2="perf-tests-repo2"
  export JENKINS_JOB_REPO_3="perf-tests-repo3"
  export OUTPUT_REPO_PATH="/path/to/release-notes-repo"

  python3 release_pipeline.py
  python3 release_pipeline.py --reset
"""

import os
import sys
import json
import subprocess
import argparse
from enum import Enum
from datetime import datetime

# Import our modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jira_collector          import fetch_release_tickets
from jenkins_collector       import fetch_jenkins_results
from release_notes_generator import generate_release_notes


# ── Configuration ─────────────────────────────────────────────────────────────

RELEASE_VERSION  = os.environ.get("RELEASE_VERSION", "")
JIRA_PROJECT_KEY = os.environ.get("JIRA_PROJECT_KEY", "UPS")
GITHUB_TOKEN     = os.environ.get("GITHUB_TOKEN", "")
GITHUB_ORG       = os.environ.get("GITHUB_ORG", "")
OUTPUT_REPO_PATH = os.environ.get("OUTPUT_REPO_PATH", ".")
CHECKPOINT_FILE  = f"/tmp/release_pipeline_{RELEASE_VERSION}.json"

REQUIRED_ENV_VARS = [
    "RELEASE_VERSION",
    "JIRA_BASE_URL",
    "JIRA_EMAIL",
    "JIRA_API_TOKEN",
    "JENKINS_BASE_URL",
    "JENKINS_USER",
    "JENKINS_API_TOKEN",
    "GITHUB_TOKEN",
    "GITHUB_ORG",
    "OUTPUT_REPO_PATH",
]


# ── Pipeline State Machine ─────────────────────────────────────────────────────

class PipelineState(Enum):
    NOT_STARTED       = "not_started"
    VALIDATING        = "validating"
    COLLECTING_JIRA   = "collecting_jira"
    COLLECTING_JENKINS = "collecting_jenkins"
    GENERATING_NOTES  = "generating_notes"
    COMMITTING        = "committing"
    COMPLETE          = "complete"
    FAILED            = "failed"


# ── Checkpoint Manager ─────────────────────────────────────────────────────────

def load_checkpoint():
    if os.path.exists(CHECKPOINT_FILE):
        with open(CHECKPOINT_FILE) as f:
            data = json.load(f)
        print(f"\n📂 Resuming checkpoint")
        print(f"   State: {data['current_state']}")
        return data

    return {
        "current_state":  PipelineState.NOT_STARTED.value,
        "release_version": RELEASE_VERSION,
        "jira_data":      None,
        "jenkins_data":   None,
        "notes_file":     None,
        "errors":         []
    }


def save_checkpoint(state):
    with open(CHECKPOINT_FILE, "w") as f:
        json.dump(state, f, indent=2, default=str)


def clear_checkpoint():
    if os.path.exists(CHECKPOINT_FILE):
        os.remove(CHECKPOINT_FILE)


def transition(state, new_state):
    print(f"\n🔄 {state['current_state']} → {new_state.value}")
    state["current_state"] = new_state.value
    save_checkpoint(state)


# ── Validation ─────────────────────────────────────────────────────────────────

def validate_environment():
    """Validate all required env vars are set."""
    missing = [v for v in REQUIRED_ENV_VARS if not os.environ.get(v)]
    if missing:
        print("❌ Missing environment variables:")
        for v in missing:
            print(f"   export {v}=your_value")
        return False

    # Validate at least one repo is configured
    repos = [os.environ.get(f"REPO_{i}") for i in range(1, 4)]
    repos = [r for r in repos if r]
    if not repos:
        print("❌ No repositories configured. Set REPO_1, REPO_2, or REPO_3")
        return False

    print(f"✅ Environment valid")
    print(f"   Release version: {RELEASE_VERSION}")
    print(f"   Jira project:    {JIRA_PROJECT_KEY}")
    print(f"   Repos:           {', '.join(repos)}")
    return True


def verify_hooks_installed():
    """Verify commit-msg hook is installed in all repos."""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    verify_script = os.path.join(script_dir, "verify-hooks.sh")

    if not os.path.exists(verify_script):
        print("   ⚠️  verify-hooks.sh not found — skipping hook check")
        return True

    result = subprocess.run(
        f"bash {verify_script}",
        shell=True, capture_output=True, text=True
    )
    print(result.stdout)
    if result.returncode != 0:
        print("   ⚠️  Some repos missing git hooks — run: bash scripts/install-hooks.sh")
        # Warning only — don't block the pipeline
    return True


# ── Git commit and push ────────────────────────────────────────────────────────

def commit_and_push_release_notes(notes_file: str, release_version: str):
    """Commit and push the release notes file."""
    repo_path = OUTPUT_REPO_PATH
    token     = GITHUB_TOKEN
    org       = GITHUB_ORG

    # Determine output repo name from path
    repo_name = os.path.basename(os.path.abspath(repo_path))

    # Check if it is a git repo
    if not os.path.exists(os.path.join(repo_path, ".git")):
        # Init new repo
        subprocess.run("git init", shell=True, cwd=repo_path)
        subprocess.run(
            f"git remote add origin https://{org}:{token}@github.com/{org}/{repo_name}.git",
            shell=True, cwd=repo_path
        )

    # Stage and commit
    subprocess.run(f"git add {os.path.basename(notes_file)}", shell=True, cwd=repo_path)

    commit_msg = (
        f"docs: release notes {release_version} — "
        f"{datetime.now().strftime('%Y-%m-%d')}"
    )
    result = subprocess.run(
        f'git commit -m "{commit_msg}"',
        shell=True, capture_output=True, text=True, cwd=repo_path
    )

    if result.returncode != 0 and "nothing to commit" not in result.stdout:
        print(f"   ❌ Commit failed: {result.stderr[:200]}")
        return False

    # Push
    push_result = subprocess.run(
        "git push origin main 2>&1",
        shell=True, capture_output=True, text=True, cwd=repo_path
    )

    if push_result.returncode != 0:
        # Try pushing to master if main fails
        push_result = subprocess.run(
            "git push origin master 2>&1",
            shell=True, capture_output=True, text=True, cwd=repo_path
        )

    if push_result.returncode != 0:
        print(f"   ❌ Push failed: {push_result.stdout[:200]}")
        print(f"   ℹ️  File is saved locally at: {notes_file}")
        print(f"   ℹ️  Push manually: git push origin main")
        return False

    print(f"   ✅ Release notes committed and pushed")
    return True


# ── Final Report ───────────────────────────────────────────────────────────────

def print_final_report(state):
    jira_data    = state.get("jira_data") or {}
    jenkins_data = state.get("jenkins_data") or {}

    # Check for any test failures
    test_issues = []
    perf_issues = []
    for repo, data in jenkins_data.items():
        if data.get("unit_tests", {}).get("status") == "FAIL":
            test_issues.append(f"{repo}: unit tests failing")
        if data.get("performance", {}).get("has_regression"):
            perf_issues.append(f"{repo}: performance regression")

    print("\n" + "="*60)
    print(f"  Release Pipeline Complete — {RELEASE_VERSION}")
    print("="*60)
    print(f"""
Release Version:  {RELEASE_VERSION}
Jira Project:     {JIRA_PROJECT_KEY}

Phase 1 — Validation:        ✅
Phase 2 — Jira Collection:   ✅  {jira_data.get('total_tickets', 0)} tickets
           Epics:             {len(jira_data.get('epics', []))}
           Stories:           {len(jira_data.get('standalone_stories', []))}
           Bugs:              {len(jira_data.get('bugs', []))}
Phase 3 — Jenkins Results:   ✅  {len(jenkins_data)} repos
Phase 4 — Release Notes:     ✅  {state.get('notes_file', 'N/A')}
Phase 5 — Git Commit:        ✅
""")

    if test_issues:
        print("⚠️  Test failures detected:")
        for issue in test_issues:
            print(f"   ❌ {issue}")

    if perf_issues:
        print("⚠️  Performance regressions detected:")
        for issue in perf_issues:
            print(f"   ⚠️  {issue}")

    if not test_issues and not perf_issues:
        print("✅ No test failures or performance regressions")

    print(f"\n📄 Release notes: {state.get('notes_file', 'N/A')}")
    print("📋 Next step: review the file and upload to wiki")
    print("="*60)


# ── Main Pipeline ──────────────────────────────────────────────────────────────

def run_pipeline():
    print(f"\n{'='*60}")
    print(f"  Release Pipeline — {RELEASE_VERSION}")
    print(f"{'='*60}")

    state   = load_checkpoint()
    current = state["current_state"]

    # ── Phase 1: Validate ──
    if current in [PipelineState.NOT_STARTED.value, PipelineState.VALIDATING.value]:
        print("\n🔍 Phase 1: Validating environment")
        transition(state, PipelineState.VALIDATING)

        if not validate_environment():
            transition(state, PipelineState.FAILED)
            return False

        verify_hooks_installed()
        transition(state, PipelineState.COLLECTING_JIRA)
        current = PipelineState.COLLECTING_JIRA.value

    # ── Phase 2: Collect Jira tickets ──
    if current == PipelineState.COLLECTING_JIRA.value:
        print("\n📋 Phase 2: Collecting Jira tickets")

        jira_data = fetch_release_tickets(RELEASE_VERSION)
        if not jira_data:
            state["errors"].append("Jira collection failed")
            transition(state, PipelineState.FAILED)
            return False

        state["jira_data"] = jira_data
        save_checkpoint(state)
        transition(state, PipelineState.COLLECTING_JENKINS)
        current = PipelineState.COLLECTING_JENKINS.value

    # ── Phase 3: Collect Jenkins results ──
    if current == PipelineState.COLLECTING_JENKINS.value:
        print("\n🔧 Phase 3: Collecting Jenkins results")

        jenkins_data = fetch_jenkins_results(RELEASE_VERSION)
        state["jenkins_data"] = jenkins_data
        save_checkpoint(state)
        transition(state, PipelineState.GENERATING_NOTES)
        current = PipelineState.GENERATING_NOTES.value

    # ── Phase 4: Generate release notes ──
    if current == PipelineState.GENERATING_NOTES.value:
        print("\n📝 Phase 4: Generating release notes")

        notes_file = generate_release_notes(
            jira_data    = state["jira_data"],
            jenkins_data = state["jenkins_data"],
            output_path  = OUTPUT_REPO_PATH
        )

        state["notes_file"] = notes_file
        save_checkpoint(state)
        transition(state, PipelineState.COMMITTING)
        current = PipelineState.COMMITTING.value

    # ── Phase 5: Commit and push ──
    if current == PipelineState.COMMITTING.value:
        print("\n📦 Phase 5: Committing release notes")

        commit_and_push_release_notes(
            state["notes_file"],
            RELEASE_VERSION
        )

        transition(state, PipelineState.COMPLETE)

    # ── Done ──
    clear_checkpoint()
    print_final_report(state)
    return True


# ── Entry Point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Release Notes Pipeline")
    parser.add_argument("--reset", action="store_true", help="Clear checkpoint and restart")
    args = parser.parse_args()

    if args.reset:
        clear_checkpoint()
        print("Checkpoint cleared — starting fresh")

    if not RELEASE_VERSION:
        print("ERROR: RELEASE_VERSION not set")
        print("  export RELEASE_VERSION=17.x")
        sys.exit(1)

    success = run_pipeline()
    sys.exit(0 if success else 1)
