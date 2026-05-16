"""
release_notes_generator.py

Part 4: Generates the release notes markdown file.

Combines:
  - Jira tickets (epics, stories, bugs)
  - Jenkins test results
  - Performance A/B comparison
  - Breaking changes (from release ticket)
  - Prerequisites (from release ticket)
  - API breaking changes (from release ticket)
"""

import os
import json
import anthropic
from datetime import datetime
from typing import Optional

client = anthropic.Anthropic()

RELEASE_VERSION   = os.environ.get("RELEASE_VERSION", "")
JIRA_PROJECT_KEY  = os.environ.get("JIRA_PROJECT_KEY", "UPS")
JIRA_BASE_URL     = os.environ.get("JIRA_BASE_URL", "")
OUTPUT_REPO_PATH  = os.environ.get("OUTPUT_REPO_PATH", ".")


def status_emoji(status: str) -> str:
    mapping = {
        "PASS":    "✅",
        "FAIL":    "❌",
        "SUCCESS": "✅",
        "FAILURE": "❌",
        "unknown": "⚠️",
    }
    return mapping.get(status.upper(), "⚠️")


def extract_breaking_changes_and_prereqs(release_ticket: Optional[dict]) -> tuple:
    """
    Use Claude to extract structured breaking changes and prerequisites
    from the release ticket description.
    Returns (breaking_changes list, prerequisites list, api_changes list)
    """
    if not release_ticket or not release_ticket.get("description"):
        return [], [], []

    description = release_ticket["description"]

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2048,
        system="You extract structured information from release ticket descriptions. Return ONLY valid JSON.",
        messages=[{
            "role": "user",
            "content": f"""Extract from this release ticket description:

{description}

Return ONLY this JSON:
{{
  "breaking_changes": [
    {{"component": "<component name>", "description": "<what changed>", "migration": "<how to migrate>"}}
  ],
  "api_changes": [
    {{"endpoint": "<endpoint or interface>", "change_type": "removed|modified|deprecated", "description": "<details>", "migration": "<migration steps>"}}
  ],
  "prerequisites": [
    {{"item": "<prerequisite>", "owner": "<team or person>", "mandatory": true}}
  ]
}}

If a section has no items return an empty array.
Extract real information — do not invent anything not in the text."""
        }]
    )

    raw = response.content[0].text.strip()
    # Strip markdown fences
    import re
    raw = re.sub(r'^```[a-z]*\n?', '', raw)
    raw = re.sub(r'\n?```$', '', raw)

    try:
        data = json.loads(raw.strip())
        return (
            data.get("breaking_changes", []),
            data.get("api_changes", []),
            data.get("prerequisites", [])
        )
    except json.JSONDecodeError:
        return [], [], []


def generate_jira_section(jira_data: dict) -> str:
    """Generate the Jira tickets section of release notes."""
    lines = []
    lines.append("## What's in This Release\n")
    lines.append(f"*Release version: {jira_data['release_version']}*\n")
    lines.append(f"*Total tickets: {jira_data['total_tickets']}*\n")

    # Epics and their stories
    if jira_data.get("epics"):
        lines.append("\n### Epics\n")
        for epic in jira_data["epics"]:
            lines.append(f"#### [{epic['key']}]({epic['url']}) — {epic['summary']}\n")
            if epic.get("description"):
                lines.append(f"{epic['description'][:300]}\n")

            if epic.get("stories"):
                lines.append("\n**Stories in this Epic:**\n")
                for story in epic["stories"]:
                    versions = ", ".join(story.get("fix_versions", []))
                    lines.append(
                        f"- [{story['key']}]({story['url']}) {story['summary']}"
                        f" *(v{versions})*\n"
                    )
            lines.append("\n")

    # Standalone stories
    if jira_data.get("standalone_stories"):
        lines.append("\n### Stories\n")
        for story in jira_data["standalone_stories"]:
            versions = ", ".join(story.get("fix_versions", []))
            lines.append(
                f"- [{story['key']}]({story['url']}) {story['summary']}"
                f" *(v{versions})*\n"
            )

    # Bugs
    if jira_data.get("bugs"):
        lines.append("\n### Bug Fixes\n")
        for bug in jira_data["bugs"]:
            versions  = ", ".join(bug.get("fix_versions", []))
            priority  = bug.get("priority", "Medium")
            emoji     = "🔴" if priority == "Critical" else "🟡" if priority == "High" else "🟢"
            lines.append(
                f"- {emoji} [{bug['key']}]({bug['url']}) {bug['summary']}"
                f" *(v{versions}, {priority})*\n"
            )

    return "".join(lines)


def generate_test_section(jenkins_data: dict) -> str:
    """Generate the test results section."""
    lines = []
    lines.append("## Test Results\n")

    if not jenkins_data:
        lines.append("*No Jenkins data available*\n")
        return "".join(lines)

    # Summary table
    lines.append("| Repository | Unit Tests | Integration Tests | Build |\n")
    lines.append("|------------|-----------|-------------------|-------|\n")

    for repo_name, data in jenkins_data.items():
        unit  = data.get("unit_tests", {})
        integ = data.get("integration", {})
        build = data.get("status", "unknown")

        unit_str  = f"{status_emoji(unit.get('status','unknown'))} {unit.get('passed',0)}/{unit.get('total',0)}"
        integ_str = f"{status_emoji(integ.get('status','unknown'))} {integ.get('passed',0)}/{integ.get('total',0)}"
        build_str = f"{status_emoji(build)} {build}"

        lines.append(f"| {repo_name} | {unit_str} | {integ_str} | {build_str} |\n")

    return "".join(lines)


def generate_performance_section(jenkins_data: dict) -> str:
    """Generate the performance test section with A/B comparison."""
    lines = []
    lines.append("## Performance Tests\n")

    if not jenkins_data:
        lines.append("*No performance data available*\n")
        return "".join(lines)

    has_any_regression = False

    for repo_name, data in jenkins_data.items():
        perf = data.get("performance", {})
        if not perf:
            continue

        lines.append(f"### {repo_name}\n")

        # Link to Jenkins job
        job_url = perf.get("job_url", data.get("build_url", ""))
        if job_url:
            build_num = data.get("build_number", "")
            lines.append(f"**Jenkins Job:** [Build #{build_num}]({job_url})\n\n")

        # A/B versions
        a_version = perf.get("a_version", "Current release")
        b_version = perf.get("b_version", "Previous release")
        lines.append(f"**A (Current):** {a_version}  \n")
        lines.append(f"**B (Previous):** {b_version}\n\n")

        # Regression flag
        has_regression = perf.get("has_regression", False)
        if has_regression:
            has_any_regression = True
            lines.append("⚠️ **PERFORMANCE REGRESSION DETECTED** — Review required before release\n\n")
        else:
            lines.append("✅ No performance regression detected\n\n")

        # Performance summary
        summary = perf.get("summary", "")
        if summary:
            lines.append("**Summary:**\n")
            lines.append("```\n")
            lines.append(f"{summary}\n")
            lines.append("```\n\n")

        # Comparison table if available
        comparison = perf.get("comparison", [])
        if comparison:
            lines.append("**Metric Comparison:**\n\n")
            lines.append("| Metric | Version A | Version B | Delta | Status |\n")
            lines.append("|--------|-----------|-----------|-------|--------|\n")
            for item in comparison:
                status_icon = "⚠️" if item.get("regression") else "✅"
                lines.append(
                    f"| {item.get('metric','')} "
                    f"| {item.get('a_value','')} "
                    f"| {item.get('b_value','')} "
                    f"| {item.get('delta','')} "
                    f"| {status_icon} |\n"
                )
            lines.append("\n")

    if has_any_regression:
        lines.append("\n> ⚠️ **Action Required:** One or more repos show performance regression. "
                     "Review Jenkins jobs before proceeding with release.\n")

    return "".join(lines)


def generate_breaking_changes_section(breaking_changes: list, api_changes: list) -> str:
    """Generate breaking changes section."""
    lines = []
    lines.append("## Breaking Changes\n")

    if not breaking_changes and not api_changes:
        lines.append("*No breaking changes in this release.*\n")
        return "".join(lines)

    if breaking_changes:
        lines.append("### Component Changes\n")
        for change in breaking_changes:
            lines.append(f"#### {change.get('component', 'Unknown')}\n")
            lines.append(f"**What changed:** {change.get('description', '')}\n\n")
            if change.get("migration"):
                lines.append(f"**Migration steps:** {change['migration']}\n\n")

    if api_changes:
        lines.append("### API Changes\n")
        for change in api_changes:
            change_type = change.get("change_type", "modified").upper()
            emoji = "🔴" if change_type == "REMOVED" else "🟡"
            lines.append(f"#### {emoji} {change_type}: `{change.get('endpoint', '')}`\n")
            lines.append(f"{change.get('description', '')}\n\n")
            if change.get("migration"):
                lines.append(f"**Migration:** {change['migration']}\n\n")

    return "".join(lines)


def generate_prerequisites_section(prerequisites: list) -> str:
    """Generate prerequisites checklist."""
    lines = []
    lines.append("## Release Prerequisites\n")
    lines.append("*Complete all items before releasing.*\n\n")

    if not prerequisites:
        lines.append("*No prerequisites defined.*\n")
        return "".join(lines)

    mandatory   = [p for p in prerequisites if p.get("mandatory", True)]
    optional    = [p for p in prerequisites if not p.get("mandatory", True)]

    if mandatory:
        lines.append("### Mandatory\n")
        for prereq in mandatory:
            owner = f" *(Owner: {prereq['owner']})*" if prereq.get("owner") else ""
            lines.append(f"- [ ] {prereq.get('item', '')}{owner}\n")
        lines.append("\n")

    if optional:
        lines.append("### Optional\n")
        for prereq in optional:
            owner = f" *(Owner: {prereq['owner']})*" if prereq.get("owner") else ""
            lines.append(f"- [ ] {prereq.get('item', '')}{owner}\n")
        lines.append("\n")

    return "".join(lines)


def generate_release_notes(
    jira_data:    dict,
    jenkins_data: dict,
    output_path:  str
) -> str:
    """
    Generate complete release notes markdown file.
    Returns the path to the generated file.
    """
    print("\n📝 Generating release notes")

    release_version = jira_data["release_version"]
    release_ticket  = jira_data.get("release_ticket")
    today           = datetime.now().strftime("%Y-%m-%d")

    # Extract breaking changes and prerequisites using Claude
    print("   Extracting breaking changes and prerequisites...")
    breaking_changes, api_changes, prerequisites = \
        extract_breaking_changes_and_prereqs(release_ticket)

    print(f"   Breaking changes: {len(breaking_changes)}")
    print(f"   API changes:      {len(api_changes)}")
    print(f"   Prerequisites:    {len(prerequisites)}")

    # ── Build the markdown document ───────────────────────────────────────────

    sections = []

    # Header
    sections.append(f"# Release Notes — {JIRA_PROJECT_KEY} {release_version}\n")
    sections.append(f"**Date:** {today}  \n")
    sections.append(f"**Release Version:** {release_version}  \n")

    if release_ticket:
        sections.append(
            f"**Release Ticket:** [{release_ticket['key']}]({release_ticket['url']})  \n"
        )

    sections.append("\n---\n\n")

    # Table of contents
    sections.append("## Table of Contents\n\n")
    sections.append("1. [What's in This Release](#whats-in-this-release)\n")
    sections.append("2. [Test Results](#test-results)\n")
    sections.append("3. [Performance Tests](#performance-tests)\n")
    sections.append("4. [Breaking Changes](#breaking-changes)\n")
    sections.append("5. [Release Prerequisites](#release-prerequisites)\n")
    sections.append("\n---\n\n")

    # Sections
    sections.append(generate_jira_section(jira_data))
    sections.append("\n---\n\n")
    sections.append(generate_test_section(jenkins_data))
    sections.append("\n---\n\n")
    sections.append(generate_performance_section(jenkins_data))
    sections.append("\n---\n\n")
    sections.append(generate_breaking_changes_section(breaking_changes, api_changes))
    sections.append("\n---\n\n")
    sections.append(generate_prerequisites_section(prerequisites))
    sections.append("\n---\n\n")

    # Footer
    sections.append("## Notes\n\n")
    sections.append("*This document was auto-generated by the release pipeline.*  \n")
    sections.append(f"*Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*  \n")
    sections.append("*Upload to wiki after manual review.*\n")

    # ── Write file ────────────────────────────────────────────────────────────

    content    = "".join(sections)
    filename   = f"RELEASE-NOTES-{release_version}.md"
    file_path  = os.path.join(output_path, filename)

    os.makedirs(output_path, exist_ok=True)
    with open(file_path, "w") as f:
        f.write(content)

    print(f"   ✅ Release notes written: {file_path}")
    print(f"   Size: {len(content)} characters")

    return file_path


if __name__ == "__main__":
    # Quick test with mock data
    mock_jira = {
        "release_version": "17.x",
        "release_ticket":  None,
        "epics":           [],
        "standalone_stories": [],
        "bugs":            [],
        "total_tickets":   0
    }
    mock_jenkins = {}
    generate_release_notes(mock_jira, mock_jenkins, ".")
