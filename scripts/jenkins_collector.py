"""
jenkins_collector.py

Part 3: Fetches Jenkins test results and A/B performance comparison.

For each repo:
  - Finds the latest successful Jenkins build for this release
  - Extracts: unit test results, integration test results
  - Extracts: performance test summary and A/B comparison
  - Returns link to the Jenkins job for detailed performance data
"""

import os
import json
import base64
import urllib.request
import urllib.error
import re
from typing import Optional


# ── Configuration ─────────────────────────────────────────────────────────────

JENKINS_BASE_URL  = os.environ.get("JENKINS_BASE_URL", "")
JENKINS_API_TOKEN = os.environ.get("JENKINS_API_TOKEN", "")
JENKINS_USER      = os.environ.get("JENKINS_USER", "")
RELEASE_VERSION   = os.environ.get("RELEASE_VERSION", "")

# Job names per repo — from env vars
# Format: JENKINS_JOB_REPO_1, JENKINS_JOB_REPO_2, JENKINS_JOB_REPO_3
# Example: JENKINS_JOB_REPO_1=my-service-performance-tests


def get_jenkins_auth():
    credentials = base64.b64encode(
        f"{JENKINS_USER}:{JENKINS_API_TOKEN}".encode()
    ).decode()
    return f"Basic {credentials}"


def jenkins_get(path: str) -> Optional[dict]:
    """Make a GET request to Jenkins REST API."""
    url = f"{JENKINS_BASE_URL}{path}"
    req = urllib.request.Request(
        url,
        headers={"Authorization": get_jenkins_auth()}
    )
    try:
        with urllib.request.urlopen(req) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as e:
        print(f"   ❌ Jenkins API error {e.code}: {path}")
        return None
    except Exception as e:
        print(f"   ❌ Jenkins request failed: {e}")
        return None


def get_latest_successful_build(job_name: str, release_version: str) -> Optional[dict]:
    """
    Find the latest successful Jenkins build for this release version.
    Assumption: build description or parameters contain the release version.
    """
    # Get list of recent builds
    job_data = jenkins_get(f"/job/{job_name}/api/json?tree=builds[number,result,description,timestamp,url,duration]{{0,20}}")

    if not job_data or "builds" not in job_data:
        print(f"   ❌ Could not fetch builds for job: {job_name}")
        return None

    builds = job_data["builds"]

    # Find latest successful build that matches release version
    for build in builds:
        if build.get("result") != "SUCCESS":
            continue

        build_number = build["number"]

        # Get build details to check parameters
        build_detail = jenkins_get(
            f"/job/{job_name}/{build_number}/api/json"
            f"?tree=result,description,timestamp,duration,url,actions[parameters[name,value]]"
        )

        if not build_detail:
            continue

        # Check if this build is for our release version
        # Check build description
        description = build_detail.get("description", "") or ""
        if release_version in description or release_version.split(".")[0] in description:
            print(f"   ✅ Found build #{build_number} for {release_version}")
            return build_detail

        # Check build parameters
        actions = build_detail.get("actions", [])
        for action in actions:
            params = action.get("parameters", [])
            for param in params:
                if param.get("name") in ("RELEASE_VERSION", "VERSION", "release") \
                   and release_version in str(param.get("value", "")):
                    print(f"   ✅ Found build #{build_number} via parameter")
                    return build_detail

    # If no version-specific build found — use latest successful
    print(f"   ⚠️  No version-specific build found — using latest successful")
    for build in builds:
        if build.get("result") == "SUCCESS":
            build_number = build["number"]
            return jenkins_get(f"/job/{job_name}/{build_number}/api/json")

    return None


def extract_test_results(job_name: str, build_number: int) -> dict:
    """Extract unit and integration test results from a build."""
    test_data = jenkins_get(
        f"/job/{job_name}/{build_number}/testReport/api/json"
        f"?tree=totalCount,failCount,skipCount,passCount"
    )

    if not test_data:
        return {
            "status":  "unknown",
            "total":   0,
            "passed":  0,
            "failed":  0,
            "skipped": 0
        }

    total   = test_data.get("totalCount", 0)
    failed  = test_data.get("failCount", 0)
    skipped = test_data.get("skipCount", 0)
    passed  = total - failed - skipped

    return {
        "status":  "PASS" if failed == 0 else "FAIL",
        "total":   total,
        "passed":  passed,
        "failed":  failed,
        "skipped": skipped
    }


def extract_performance_summary(job_name: str, build_number: int, build_url: str) -> dict:
    """
    Extract A/B performance comparison from Jenkins build.

    Assumption: Jenkins job has a "Performance" section in build description
    or a specific artifact file named performance-summary.json or similar.

    We try multiple approaches:
    1. Build description (HTML)
    2. performance-summary.json artifact
    3. console output parsing
    """
    result = {
        "job_url":      build_url,
        "job_name":     job_name,
        "build_number": build_number,
        "has_regression": False,
        "summary":      "",
        "a_version":    "",
        "b_version":    "",
        "comparison":   []
    }

    # Approach 1 — try performance-summary.json artifact
    artifact_data = jenkins_get(
        f"/job/{job_name}/{build_number}/artifact/performance-summary.json"
    )
    if artifact_data and isinstance(artifact_data, dict):
        result.update({
            "summary":        artifact_data.get("summary", ""),
            "a_version":      artifact_data.get("a_version", ""),
            "b_version":      artifact_data.get("b_version", ""),
            "has_regression": artifact_data.get("has_regression", False),
            "comparison":     artifact_data.get("comparison", [])
        })
        return result

    # Approach 2 — parse console output for performance section
    console_url = f"{JENKINS_BASE_URL}/job/{job_name}/{build_number}/consoleText"
    req = urllib.request.Request(
        console_url,
        headers={"Authorization": get_jenkins_auth()}
    )
    try:
        with urllib.request.urlopen(req) as response:
            console_text = response.read().decode("utf-8", errors="ignore")

        # Look for performance section markers
        # Assumption: performance summary is between
        # === PERFORMANCE SUMMARY === and === END PERFORMANCE SUMMARY ===
        perf_match = re.search(
            r"=== PERFORMANCE SUMMARY ===(.*?)=== END PERFORMANCE SUMMARY ===",
            console_text,
            re.DOTALL
        )

        if perf_match:
            perf_section = perf_match.group(1).strip()
            result["summary"] = perf_section[:2000]  # cap at 2000 chars

            # Check for regression keywords
            regression_keywords = ["regression", "degradation", "slower", "FAIL", "threshold exceeded"]
            result["has_regression"] = any(
                kw.lower() in perf_section.lower()
                for kw in regression_keywords
            )

            # Try to extract A vs B versions
            a_match = re.search(r"Version A[:\s]+([^\n]+)", perf_section)
            b_match = re.search(r"Version B[:\s]+([^\n]+)", perf_section)
            if a_match:
                result["a_version"] = a_match.group(1).strip()
            if b_match:
                result["b_version"] = b_match.group(1).strip()

        else:
            result["summary"] = "Performance summary section not found in console output. See job URL for details."

    except Exception as e:
        result["summary"] = f"Could not fetch console output: {e}"

    return result


def fetch_jenkins_results(release_version: str) -> dict:
    """
    Fetch Jenkins results for all configured repos.
    Returns dict keyed by repo name.
    """
    print(f"\n🔧 Fetching Jenkins results for release {release_version}")

    all_results = {}

    for i in range(1, 4):
        repo_var = f"REPO_{i}"
        job_var  = f"JENKINS_JOB_REPO_{i}"

        repo_name = os.environ.get(repo_var, "")
        job_name  = os.environ.get(job_var, "")

        if not repo_name or not job_name:
            continue

        print(f"\n   Processing repo: {repo_name} | job: {job_name}")

        # Find latest successful build
        build = get_latest_successful_build(job_name, release_version)

        if not build:
            all_results[repo_name] = {
                "repo":          repo_name,
                "job_name":      job_name,
                "status":        "NO_BUILD_FOUND",
                "unit_tests":    {"status": "unknown"},
                "integration":   {"status": "unknown"},
                "performance":   {"summary": "No build found"},
                "job_url":       f"{JENKINS_BASE_URL}/job/{job_name}"
            }
            continue

        build_number = build["number"]
        build_url    = build.get("url", f"{JENKINS_BASE_URL}/job/{job_name}/{build_number}")
        duration_ms  = build.get("duration", 0)
        duration_min = round(duration_ms / 60000, 1)

        print(f"   Build #{build_number} — duration: {duration_min}m")

        # Extract test results
        test_results = extract_test_results(job_name, build_number)

        # Extract performance summary
        perf_results = extract_performance_summary(job_name, build_number, build_url)

        all_results[repo_name] = {
            "repo":         repo_name,
            "job_name":     job_name,
            "build_number": build_number,
            "build_url":    build_url,
            "duration_min": duration_min,
            "status":       build.get("result", "UNKNOWN"),
            "unit_tests":   test_results,
            "integration":  test_results,   # same endpoint — separate if different jobs
            "performance":  perf_results
        }

        # Status summary
        test_status = test_results["status"]
        regression  = "⚠️  REGRESSION" if perf_results["has_regression"] else "✅ No regression"
        print(f"   Tests: {test_status} ({test_results['passed']}/{test_results['total']})")
        print(f"   Performance: {regression}")

    return all_results


if __name__ == "__main__":
    if not all([JENKINS_BASE_URL, JENKINS_API_TOKEN, JENKINS_USER, RELEASE_VERSION]):
        print("ERROR: Set JENKINS_BASE_URL, JENKINS_API_TOKEN, JENKINS_USER, RELEASE_VERSION")
    else:
        result = fetch_jenkins_results(RELEASE_VERSION)
        print(json.dumps(result, indent=2))
