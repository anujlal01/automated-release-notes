# Release Notes Pipeline

Automated release notes generator for multi-repo submodule releases.
Takes a release version, collects Jira tickets, Jenkins test results,
and performance A/B comparisons, and generates a structured markdown
release notes file ready for wiki upload.

---

## What This Pipeline Does

```
You run: python3 release_pipeline.py
                    ↓
Validates all environment variables are set
                    ↓
Verifies git commit-msg hooks are installed in all repos
                    ↓
Fetches all closed Jira tickets where fixVersion = 17.x
(Epics + their Stories, standalone Stories, Bugs)
                    ↓
Fetches the release ticket UPS-RELEASE-17.x
(Breaking changes, API changes, prerequisites)
                    ↓
Fetches Jenkins build results for each repo
(Unit tests, integration tests, performance summary)
                    ↓
Compares A/B performance (current vs previous release)
Flags any performance regressions
                    ↓
Generates RELEASE-NOTES-17.x.md with:
  - All Jira tickets grouped by Epic/Story/Bug
  - Test results table
  - Performance A/B comparison
  - Breaking changes
  - API changes
  - Prerequisites checklist
                    ↓
Commits and pushes to your release notes repo
                    ↓
Dev manually uploads to wiki
```

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                       ENTRY POINT                            │
│                  release_pipeline.py                         │
│                                                              │
│  State machine with 5 phases + checkpoint resume            │
└──────┬──────────────┬──────────────┬────────────────────────┘
       │              │              │
┌──────▼──────┐ ┌─────▼──────┐ ┌────▼───────────────────────┐
│    Jira     │ │  Jenkins   │ │   Release Notes Generator  │
│  Collector  │ │  Collector │ │   (Claude-powered)         │
│             │ │            │ │                            │
│ Fetches:    │ │ Fetches:   │ │ Generates:                 │
│ - Epics     │ │ - Unit     │ │ - Jira summary section     │
│ - Stories   │ │   tests    │ │ - Test results table       │
│ - Bugs      │ │ - Integ.   │ │ - Performance A/B section  │
│ - Release   │ │   tests    │ │ - Breaking changes         │
│   ticket    │ │ - Perf A/B │ │ - Prerequisites checklist  │
└─────────────┘ └────────────┘ └────────────────────────────┘
       │              │              │
┌──────▼──────────────▼──────────────▼──────────────────────┐
│                  RELIABILITY LAYER                          │
│                                                             │
│  Checkpoints   saves after every phase, resumes on crash   │
│  State machine always knows exact position                  │
│  Error handling each phase logs and continues if possible   │
└─────────────────────────────────────────────────────────────┘
       │
┌──────▼──────────────────────────────────────────────────────┐
│                   GIT HOOKS                                  │
│              git-hooks/commit-msg                            │
│                                                              │
│  Blocks any commit without a Jira ticket reference          │
│  Installed via: bash scripts/install-hooks.sh               │
└──────────────────────────────────────────────────────────────┘
```

---

## File Structure

```
release-pipeline/
├── release_pipeline.py          ← main orchestrator (run this)
├── scripts/
│   ├── jira_collector.py        ← fetches Jira tickets
│   ├── jenkins_collector.py     ← fetches Jenkins results
│   ├── release_notes_generator.py ← generates markdown
│   ├── install-hooks.sh         ← installs git hook in repos
│   └── verify-hooks.sh          ← verifies hooks are installed
├── git-hooks/
│   └── commit-msg               ← the git hook file
└── README.md                    ← this file
```

---

## Assumptions

The following assumptions were made during design.
If your setup differs, see the configuration section to override.

### Jira
1. All tickets use a single project key (default: `UPS`)
2. Release version is stored in the Jira `fixVersion` field
3. `17.x` means all tickets with fixVersion starting with `17.` (17.1, 17.2, etc.)
4. Only `Closed` tickets are included in release notes
5. Only `Epic`, `Story`, `Task`, `Bug` issue types are included
6. The release ticket key follows the format: `{PROJECT_KEY}-RELEASE-{version}`
   e.g. `UPS-RELEASE-17.x`
7. Breaking changes and prerequisites are in the release ticket description
   in free-form text — Claude extracts them automatically
8. Stories belong to Epics via the Jira `parent` field

### Jenkins
9. One Jenkins job per repository (not one shared job)
10. Jenkins job name is fixed (same every release), stored in env var
11. The correct build is identified by finding the latest `SUCCESS` build
    that matches the release version in build parameters or description
12. Performance summary is between markers in console output:
    `=== PERFORMANCE SUMMARY ===` ... `=== END PERFORMANCE SUMMARY ===`
    OR available as `performance-summary.json` artifact
13. A/B comparison means: A = current release being shipped, B = previous release
14. Performance regression keywords: `regression`, `degradation`, `slower`,
    `FAIL`, `threshold exceeded`

### GitHub
15. All repositories are in the same GitHub organization
16. 1-3 repositories per release (configurable)
17. Release notes are committed to a separate `OUTPUT_REPO_PATH` repo
18. Branch name is `main` (falls back to `master`)

### Git Hooks
19. The commit-msg hook checks for `{JIRA_PROJECT_KEY}-{numbers}` pattern
20. Case-insensitive matching (ups-123 and UPS-123 both accepted)
21. Jira reference can appear anywhere in the commit message

### General
22. Python 3.8+ is available
23. `git` is available in PATH
24. Network access to Jira, Jenkins, and GitHub APIs from the machine running the pipeline

---

## Prerequisites

### 1. Python 3.8+
```bash
python3 --version
```

### 2. Anthropic API Key
The release notes generator uses Claude to extract breaking changes
and prerequisites from the release ticket description.

Get yours at: https://console.anthropic.com/settings/keys

### 3. Jira API Token
1. Go to: https://id.atlassian.com/manage-profile/security/api-tokens
2. Click **Create API token**
3. Label: `release-pipeline`
4. Copy immediately — shown only once

### 4. Jenkins API Token
1. Go to Jenkins → Your name (top right) → Configure
2. Add new Token → Generate
3. Copy immediately

### 5. GitHub Personal Access Token
1. Go to: https://github.com/settings/tokens/new
2. Scope: check **repo**
3. Copy immediately

---

## Configuration

Set these environment variables before running.
Add to `~/.zshrc` or `~/.bash_profile` for persistence.

### Required

```bash
# Release
export RELEASE_VERSION="17.x"              # e.g. 17.x, 17.2, 18.x

# Jira
export JIRA_BASE_URL="https://yourco.atlassian.net"
export JIRA_EMAIL="you@company.com"
export JIRA_API_TOKEN="your_jira_api_token"

# Jenkins
export JENKINS_BASE_URL="https://jenkins.yourco.com"
export JENKINS_USER="your_jenkins_username"
export JENKINS_API_TOKEN="your_jenkins_api_token"

# GitHub
export GITHUB_TOKEN="ghp_your_token"
export GITHUB_ORG="your_github_org"

# Output — where to write the release notes markdown file
export OUTPUT_REPO_PATH="/path/to/release-notes-repo"

# Anthropic (for Claude-powered extraction)
export ANTHROPIC_API_KEY="sk-ant-your_key"

# Repositories (1 to 3)
export REPO_1="first-repo-name"
export REPO_2="second-repo-name"
export REPO_3="third-repo-name"

# Jenkins job names per repo (must match exactly in Jenkins)
export JENKINS_JOB_REPO_1="first-repo-perf-tests"
export JENKINS_JOB_REPO_2="second-repo-perf-tests"
export JENKINS_JOB_REPO_3="third-repo-perf-tests"
```

### Optional

```bash
# Jira project key (default: UPS)
export JIRA_PROJECT_KEY="UPS"
```

### Verify configuration

```bash
echo "Release:  $RELEASE_VERSION"
echo "Jira:     $JIRA_BASE_URL ($JIRA_PROJECT_KEY)"
echo "Jenkins:  $JENKINS_BASE_URL"
echo "GitHub:   $GITHUB_ORG"
echo "Repos:    $REPO_1, $REPO_2, $REPO_3"
echo "Output:   $OUTPUT_REPO_PATH"
```

---

## How to Run

### Step 1 — Install git hooks in all repos

```bash
# Set repo paths
export REPO_1="/path/to/first-repo"
export REPO_2="/path/to/second-repo"
export REPO_3="/path/to/third-repo"

# Install
bash scripts/install-hooks.sh

# Verify
bash scripts/verify-hooks.sh
```

### Step 2 — Run the pipeline

```bash
cd /path/to/release-pipeline
python3 release_pipeline.py
```

### Step 3 — If it fails midway, just rerun

The pipeline saves a checkpoint after every phase.
If it crashes at Phase 3 it resumes from Phase 3:

```bash
python3 release_pipeline.py
# Output: Resuming checkpoint
#         State: collecting_jenkins
```

### Step 4 — Force restart from scratch

```bash
python3 release_pipeline.py --reset
```

### Step 5 — Review and upload

1. Open `RELEASE-NOTES-{version}.md` in `OUTPUT_REPO_PATH`
2. Review all sections
3. Upload to your wiki manually

---

## Testing Individual Parts

Each module can be run and tested independently.

### Test Jira collection only

```bash
export RELEASE_VERSION="17.x"
export JIRA_BASE_URL="https://yourco.atlassian.net"
export JIRA_EMAIL="you@company.com"
export JIRA_API_TOKEN="your_token"
export JIRA_PROJECT_KEY="UPS"

python3 scripts/jira_collector.py
```

### Test Jenkins collection only

```bash
export JENKINS_BASE_URL="https://jenkins.yourco.com"
export JENKINS_USER="your_user"
export JENKINS_API_TOKEN="your_token"
export RELEASE_VERSION="17.x"
export REPO_1="your-repo"
export JENKINS_JOB_REPO_1="your-job-name"

python3 scripts/jenkins_collector.py
```

### Test release notes generation only

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
export RELEASE_VERSION="17.x"
export OUTPUT_REPO_PATH="/tmp"

# Runs with mock data — no Jira or Jenkins needed
python3 scripts/release_notes_generator.py
```

### Test git hook only

```bash
# Test rejection
cd /path/to/any-repo
echo "test" > test.txt
git add test.txt
git commit -m "no jira ticket here"   # should FAIL

# Test acceptance
git commit -m "UPS-123: test commit"  # should PASS
```

---

## Debugging

### Pipeline fails at Phase 2 (Jira)

```bash
# Check Jira connectivity
curl -u "$JIRA_EMAIL:$JIRA_API_TOKEN" \
  "$JIRA_BASE_URL/rest/api/3/myself" | python3 -m json.tool

# Check release ticket exists
curl -u "$JIRA_EMAIL:$JIRA_API_TOKEN" \
  "$JIRA_BASE_URL/rest/api/3/issue/UPS-RELEASE-17.x" | python3 -m json.tool
```

**Common causes:**
- `401` → wrong JIRA_API_TOKEN or JIRA_EMAIL
- `404` → release ticket `UPS-RELEASE-17.x` does not exist in Jira
- `0 tickets found` → check fixVersion naming in Jira matches RELEASE_VERSION pattern

---

### Pipeline fails at Phase 3 (Jenkins)

```bash
# Check Jenkins connectivity
curl -u "$JENKINS_USER:$JENKINS_API_TOKEN" \
  "$JENKINS_BASE_URL/api/json" | python3 -m json.tool

# Check specific job exists
curl -u "$JENKINS_USER:$JENKINS_API_TOKEN" \
  "$JENKINS_BASE_URL/job/$JENKINS_JOB_REPO_1/api/json" | python3 -m json.tool
```

**Common causes:**
- `401` → wrong JENKINS_API_TOKEN or JENKINS_USER
- `404` → job name in JENKINS_JOB_REPO_1 does not exist
- `No build found` → no successful build matches the release version

If Jenkins job names differ per environment, update the env vars:
```bash
export JENKINS_JOB_REPO_1="exact-job-name-in-jenkins"
```

---

### Performance summary not found

If you see `"Performance summary section not found in console output"`:

Your Jenkins job needs to output the performance summary between these markers:
```
echo "=== PERFORMANCE SUMMARY ==="
# ... your performance output here ...
echo "=== END PERFORMANCE SUMMARY ==="
```

Alternatively, write a `performance-summary.json` artifact with this structure:
```json
{
  "summary": "Overall: no regression detected",
  "a_version": "17.x",
  "b_version": "16.x",
  "has_regression": false,
  "comparison": [
    {
      "metric": "API response time p99",
      "a_value": "120ms",
      "b_value": "115ms",
      "delta": "+4%",
      "regression": false
    }
  ]
}
```

---

### Git hook not blocking commits

```bash
# Verify hook is executable
ls -la /path/to/repo/.git/hooks/commit-msg

# If not executable
chmod +x /path/to/repo/.git/hooks/commit-msg

# Test manually
echo "no jira ticket" | bash /path/to/repo/.git/hooks/commit-msg /dev/stdin
# Should print rejection message and exit 1
```

---

### Resume after crash

```bash
# See current checkpoint state
cat /tmp/release_pipeline_17.x.json | python3 -m json.tool

# Delete checkpoint to restart
python3 release_pipeline.py --reset
```

---

## Output Format

The generated `RELEASE-NOTES-17.x.md` contains:

```
# Release Notes — UPS 17.x
Date: 2025-05-15
Release Ticket: UPS-RELEASE-17.x

## Table of Contents
1. What's in This Release
2. Test Results
3. Performance Tests
4. Breaking Changes
5. Release Prerequisites

## What's in This Release
### Epics
  Epic: UPS-100 — New payment flow
    Stories: UPS-101, UPS-102, UPS-103

### Bug Fixes
  UPS-200 — Fix login redirect (17.1, High)

## Test Results
| Repository | Unit Tests | Integration | Build |
|------------|-----------|-------------|-------|
| repo-1     | ✅ 245/245 | ✅ 89/89   | ✅    |

## Performance Tests
  Version A: 17.x  Version B: 16.x
  ✅ No regression detected
  [Link to Jenkins job]

## Breaking Changes
  API: POST /v1/payment — response format changed
  Migration: update client to use new response schema

## Release Prerequisites
  - [ ] Feature flag UPS_NEW_PAYMENT enabled in prod
  - [ ] Database migration v17 applied
  - [ ] Ops team notified
```

---

## Environment Variables Reference

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `RELEASE_VERSION` | ✅ | — | e.g. `17.x` or `17.2` |
| `JIRA_BASE_URL` | ✅ | — | `https://yourco.atlassian.net` |
| `JIRA_EMAIL` | ✅ | — | Your Jira login email |
| `JIRA_API_TOKEN` | ✅ | — | Jira API token |
| `JIRA_PROJECT_KEY` | ❌ | `UPS` | Jira project key |
| `JENKINS_BASE_URL` | ✅ | — | `https://jenkins.yourco.com` |
| `JENKINS_USER` | ✅ | — | Jenkins username |
| `JENKINS_API_TOKEN` | ✅ | — | Jenkins API token |
| `GITHUB_TOKEN` | ✅ | — | GitHub PAT with repo scope |
| `GITHUB_ORG` | ✅ | — | GitHub organization name |
| `OUTPUT_REPO_PATH` | ✅ | — | Path to write release notes |
| `ANTHROPIC_API_KEY` | ✅ | — | Claude API key |
| `REPO_1` | ✅ | — | First repo name |
| `REPO_2` | ❌ | — | Second repo name (optional) |
| `REPO_3` | ❌ | — | Third repo name (optional) |
| `JENKINS_JOB_REPO_1` | ✅ | — | Jenkins job for REPO_1 |
| `JENKINS_JOB_REPO_2` | ❌ | — | Jenkins job for REPO_2 |
| `JENKINS_JOB_REPO_3` | ❌ | — | Jenkins job for REPO_3 |
