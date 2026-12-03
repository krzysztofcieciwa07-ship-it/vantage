"""Resolve an exact trusted Vantage Verify identity from workflow_run metadata."""
import argparse
import json
import re
from pathlib import Path

REPOSITORY_PATTERN = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
COMMIT_PATTERN = re.compile(r"[a-fA-F0-9]{40}\Z")
WORKFLOW_PATH = ".github/workflows/verify.yml"
WORKFLOW_NAME = "Vantage Verify"
WORKFLOW_ID = 362293558


def resolve(event, repository):
    if not isinstance(repository, str) or not REPOSITORY_PATTERN.fullmatch(repository):
        raise ValueError("invalid target repository")
    if not isinstance(event, dict):
        raise ValueError("invalid workflow_run event")

    event_repository = event.get("repository")
    if not isinstance(event_repository, dict) or event_repository.get("full_name") != repository:
        raise ValueError("triggering repository mismatch")

    workflow = event.get("workflow")
    if not isinstance(workflow, dict):
        raise ValueError("missing source workflow metadata")
    if (
        type(workflow.get("id")) is not int
        or workflow["id"] != WORKFLOW_ID
        or workflow.get("name") != WORKFLOW_NAME
        or workflow.get("path") != WORKFLOW_PATH
    ):
        raise ValueError("source workflow metadata mismatch")

    run = event.get("workflow_run")
    if not isinstance(run, dict):
        raise ValueError("missing source workflow run")
    source_repository = run.get("repository")
    if not isinstance(source_repository, dict) or source_repository.get("full_name") != repository:
        raise ValueError("source repository mismatch")
    if (
        type(run.get("workflow_id")) is not int
        or run["workflow_id"] != WORKFLOW_ID
        or run.get("name") != WORKFLOW_NAME
        or run.get("path") != WORKFLOW_PATH
    ):
        raise ValueError("source workflow run identity mismatch")
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        raise ValueError("source workflow is not a successful completed run")

    sha = run.get("head_sha")
    if not isinstance(sha, str) or not COMMIT_PATTERN.fullmatch(sha):
        raise ValueError("invalid source commit")
    run_id = run.get("id")
    if type(run_id) is not int or run_id < 1:
        raise ValueError("invalid source run ID")
    run_attempt = run.get("run_attempt")
    if type(run_attempt) is not int or run_attempt < 1:
        raise ValueError("invalid source run attempt")

    event_type = run.get("event")
    if event_type == "pull_request":
        pull_requests = run.get("pull_requests")
        if not isinstance(pull_requests, list) or len(pull_requests) != 1:
            raise ValueError("pull request identity missing or ambiguous")
        pr = pull_requests[0]
        if not isinstance(pr, dict) or type(pr.get("number")) is not int or pr["number"] < 1:
            raise ValueError("invalid pull request number")
        # If GitHub supplies the nested head SHA, it must agree with the run SHA.
        head = pr.get("head")
        if head is not None and (not isinstance(head, dict) or head.get("sha") != sha):
            raise ValueError("pull request source commit mismatch")
        expected_ref = f"refs/pull/{pr['number']}/merge"
    elif event_type in ("push", "workflow_dispatch"):
        if run.get("head_branch") != "main":
            raise ValueError("only main-branch direct runs are eligible")
        expected_ref = "refs/heads/main"
    else:
        raise ValueError("unsupported source event")

    return {
        "EXPECTED_IDENTITY": f"https://github.com/{repository}/{WORKFLOW_PATH}@{expected_ref}",
        "EXPECTED_COMMIT": sha,
        "EXPECTED_RUN_ID": str(run_id),
        "EXPECTED_RUN_ATTEMPT": str(run_attempt),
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
        parser.exit(1, f"BLOCKED: {exc}\n")
    for key, value in values.items():
        print(f"{key}={value}")


if __name__ == "__main__":
    main()
