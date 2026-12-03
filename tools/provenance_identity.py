"""Resolve an exact trusted source-workflow identity from workflow_run JSON."""
import argparse
import json
import re
from pathlib import Path

REPOSITORY_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\\Z")
COMMIT_RE = re.compile(r"[a-fA-F0-9]{40}\\Z")
WORKFLOW_PATH = ".github/workflows/verify.yml"


def resolve(event, repository):
    if not isinstance(repository, str) or not REPOSITORY_RE.fullmatch(repository):
        raise ValueError("invalid expected repository")
    if not isinstance(event, dict) or not isinstance(event.get("repository"), dict):
        raise ValueError("missing event repository")
    if event["repository"].get("full_name") != repository:
        raise ValueError("event repository mismatch")

    run = event.get("workflow_run")
    if not isinstance(run, dict):
        raise ValueError("missing source workflow run")
    for key in ("repository", "head_repository"):
        value = run.get(key)
        if not isinstance(value, dict) or value.get("full_name") != repository:
            raise ValueError("source " + key + " mismatch")
    if run.get("name") != "Vantage Verify":
        raise ValueError("unexpected source workflow")
    if run.get("path") != WORKFLOW_PATH:
        raise ValueError("source workflow path mismatch")
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        raise ValueError("source workflow is not a successful completed run")

    sha = run.get("head_sha")
    if not isinstance(sha, str) or not COMMIT_RE.fullmatch(sha):
        raise ValueError("invalid source commit SHA")
    run_id = run.get("id")
    attempt = run.get("run_attempt")
    if type(run_id) is not int or run_id < 1:
        raise ValueError("invalid source run ID")
    if type(attempt) is not int or attempt < 1:
        raise ValueError("invalid source run attempt")

    event_type = run.get("event")
    prs = run.get("pull_requests")
    if event_type == "pull_request":
        if not isinstance(prs, list) or len(prs) != 1:
            raise ValueError("pull request linkage missing or ambiguous")
        pr = prs[0]
        if not isinstance(pr, dict) or type(pr.get("number")) is not int or pr["number"] < 1:
            raise ValueError("invalid pull request number")
        head = pr.get("head")
        if not isinstance(head, dict) or head.get("sha") != sha:
            raise ValueError("pull request head SHA mismatch")
        ref = f"refs/pull/{pr['number']}/merge"
    elif event_type in ("push", "workflow_dispatch"):
        if run.get("head_branch") != "main":
            raise ValueError("direct source workflow is allowed only on main")
        if prs not in ([], None):
            raise ValueError("direct run unexpectedly contains pull request linkage")
        ref = "refs/heads/main"
    else:
        raise ValueError("unsupported source workflow event")

    return {
        "EXPECTED_IDENTITY": f"https://github.com/{repository}/{WORKFLOW_PATH}@{ref}",
        "EXPECTED_COMMIT": sha,
        "EXPECTED_RUN_ID": str(run_id),
        "EXPECTED_RUN_ATTEMPT": str(attempt),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--event", type=Path, required=True)
    parser.add_argument("--repository", required=True)
    args = parser.parse_args()
    try:
        event = json.loads(args.event.read_text(encoding="utf-8"))
        values = resolve(event, args.repository)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.exit(1, f"BLOCKED: {exc}\\n")
    for key, value in values.items():
        print(f"{key}={value}")


if __name__ == "__main__":
    main()
