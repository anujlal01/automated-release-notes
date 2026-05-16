"""
jira_collector.py

Part 2: Collects all Jira tickets going into a release.

Fetches:
  - All closed tickets where releasedVersion matches RELEASE_VERSION (e.g. 17.x)
  - Epics with their child stories
  - Standalone stories not part of any epic
  - Bugs (can span multiple sprints e.g. 17.1, 17.2)
  - The release ticket UPS-RELEASE-{version} for breaking changes + prerequisites
"""

import os
import json
import base64
import urllib.request
import urllib.error
import re
from typing import Optional


# ── Configuration ─────────────────────────────────────────────────────────────

JIRA_BASE_URL    = os.environ.get("JIRA_BASE_URL", "")
JIRA_EMAIL       = os.environ.get("JIRA_EMAIL", "")
JIRA_API_TOKEN   = os.environ.get("JIRA_API_TOKEN", "")
JIRA_PROJECT_KEY = os.environ.get("JIRA_PROJECT_KEY", "UPS")
RELEASE_VERSION  = os.environ.get("RELEASE_VERSION", "")   # e.g. "17.x"


def get_auth_header():
    credentials = base64.b64encode(
        f"{JIRA_EMAIL}:{JIRA_API_TOKEN}".encode()
    ).decode()
    return f"Basic {credentials}"


def jira_get(path: str) -> Optional[dict]:
    """Make a GET request to Jira REST API."""
    url = f"{JIRA_BASE_URL}/rest/api/3{path}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": get_auth_header(),
            "Content-Type":  "application/json"
        }
    )
    try:
        with urllib.request.urlopen(req) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as e:
        print(f"   ❌ Jira API error {e.code}: {path}")
        return None
    except Exception as e:
        print(f"   ❌ Jira request failed: {e}")
        return None


def extract_text(node) -> str:
    """Extract plain text from Atlassian Document Format."""
    if not node:
        return ""
    if isinstance(node, str):
        return node
    if node.get("type") == "text":
        return node.get("text", "")
    result = ""
    for child in node.get("content", []):
        result += extract_text(child) + " "
    return result.strip()


def get_version_pattern(release_version: str) -> str:
    """
    Convert release version to regex pattern.
    '17.x' matches 17.1, 17.2, 17.3 etc.
    '17.2' matches only 17.2.
    """
    major = release_version.split(".")[0]
    if release_version.endswith(".x"):
        return f"^{major}\\."
    return f"^{re.escape(release_version)}$"


def ticket_matches_release(fix_versions: list, version_pattern: str) -> bool:
    """Check if any of the ticket's fixVersions match the release pattern."""
    for v in fix_versions:
        version_name = v.get("name", "")
        if re.match(version_pattern, version_name):
            return True
    return False


def fetch_release_tickets(release_version: str) -> dict:
    """
    Fetch all Jira tickets for this release.
    Returns structured dict with epics, stories, bugs, release_ticket.
    """
    print(f"\n📋 Fetching Jira tickets for release {release_version}")

    version_pattern = get_version_pattern(release_version)
    major_version   = release_version.split(".")[0]

    # ── Fetch release ticket (breaking changes + prerequisites) ──────────────
    release_ticket_key = f"{JIRA_PROJECT_KEY}-RELEASE-{release_version}"
    print(f"   Fetching release ticket: {release_ticket_key}")

    release_ticket_data = jira_get(f"/issue/{release_ticket_key}")
    release_ticket = None

    if release_ticket_data and "fields" in release_ticket_data:
        fields = release_ticket_data["fields"]
        release_ticket = {
            "key":           release_ticket_key,
            "summary":       fields.get("summary", ""),
            "description":   extract_text(fields.get("description", {})),
            "url":           f"{JIRA_BASE_URL}/browse/{release_ticket_key}"
        }
        print(f"   ✅ Release ticket found: {release_ticket['summary']}")
    else:
        print(f"   ⚠️  Release ticket {release_ticket_key} not found")

    # ── JQL to find all closed tickets for this release ──────────────────────
    # Matches fixVersion 17.1, 17.2, 17.3 etc for release 17.x
    jql = (
        f"project = {JIRA_PROJECT_KEY} "
        f"AND fixVersion ~ \"{major_version}.\" "
        f"AND status = Closed "
        f"AND issuetype in (Epic, Story, Bug, Task) "
        f"ORDER BY issuetype ASC, key ASC"
    )

    print(f"   Running JQL: {jql}")

    # Paginate through all results
    all_issues = []
    start_at   = 0
    max_results = 100

    while True:
        result = jira_get(
            f"/search?jql={urllib.parse.quote(jql)}"
            f"&startAt={start_at}&maxResults={max_results}"
            f"&fields=summary,description,issuetype,fixVersions,"
            f"status,parent,subtasks,priority,assignee"
        )

        if not result or "issues" not in result:
            break

        issues = result["issues"]
        all_issues.extend(issues)

        if len(issues) < max_results:
            break
        start_at += max_results

    print(f"   Found {len(all_issues)} total tickets")

    # ── Filter by exact version pattern ──────────────────────────────────────
    matched_issues = [
        issue for issue in all_issues
        if ticket_matches_release(
            issue["fields"].get("fixVersions", []),
            version_pattern
        )
    ]

    print(f"   Matching release {release_version}: {len(matched_issues)} tickets")

    # ── Categorize into epics, stories, bugs ─────────────────────────────────
    epics    = {}
    stories  = []
    bugs     = []
    others   = []

    for issue in matched_issues:
        fields      = issue["fields"]
        issue_type  = fields["issuetype"]["name"].lower()
        key         = issue["key"]
        summary     = fields.get("summary", "")
        description = extract_text(fields.get("description", {}))
        fix_versions = [v["name"] for v in fields.get("fixVersions", [])]
        priority    = fields.get("priority", {}).get("name", "Medium")
        url         = f"{JIRA_BASE_URL}/browse/{key}"

        ticket = {
            "key":         key,
            "summary":     summary,
            "description": description[:500],   # truncate for release notes
            "fix_versions": fix_versions,
            "priority":    priority,
            "url":         url,
            "type":        issue_type
        }

        if issue_type == "epic":
            epics[key] = {**ticket, "stories": []}

        elif issue_type in ("story", "task"):
            # Check if this story belongs to an epic
            parent = fields.get("parent", {})
            parent_key = parent.get("key", "") if parent else ""
            ticket["epic_key"] = parent_key
            stories.append(ticket)

        elif issue_type == "bug":
            bugs.append(ticket)

        else:
            others.append(ticket)

    # ── Attach stories to their epics ────────────────────────────────────────
    standalone_stories = []
    for story in stories:
        epic_key = story.get("epic_key", "")
        if epic_key and epic_key in epics:
            epics[epic_key]["stories"].append(story)
        else:
            standalone_stories.append(story)

    result = {
        "release_version":   release_version,
        "release_ticket":    release_ticket,
        "epics":             list(epics.values()),
        "standalone_stories": standalone_stories,
        "bugs":              bugs,
        "others":            others,
        "total_tickets":     len(matched_issues)
    }

    # ── Summary ───────────────────────────────────────────────────────────────
    print(f"\n   📊 Ticket breakdown:")
    print(f"      Epics:             {len(epics)}")
    print(f"      Stories in epics:  {sum(len(e['stories']) for e in epics.values())}")
    print(f"      Standalone stories:{len(standalone_stories)}")
    print(f"      Bugs:              {len(bugs)}")
    print(f"      Other:             {len(others)}")
    print(f"      Total:             {len(matched_issues)}")

    return result


# ── Fix missing import ────────────────────────────────────────────────────────
import urllib.parse


if __name__ == "__main__":
    # Quick test
    if not all([JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN, RELEASE_VERSION]):
        print("ERROR: Set JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN, RELEASE_VERSION")
    else:
        result = fetch_release_tickets(RELEASE_VERSION)
        print(json.dumps(result, indent=2))
