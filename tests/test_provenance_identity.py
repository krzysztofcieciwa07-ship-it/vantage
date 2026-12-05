from __future__ import annotations

import copy
import pytest

from tools.provenance_identity import resolve

REPO = "krzysztofcieciwa07-ship-it/vantage"


def valid_pr_event():
    sha = "a" * 40
    return {
        "repository": {"full_name": REPO},
        "workflow": {"id": 362293558, "name": "Vantage Verify", "path": ".github/workflows/verify.yml"},
        "workflow_run": {
            "id": 9001,
            "run_attempt": 2,
            "workflow_id": 362293558,
            "name": "Vantage Verify",
            "path": ".github/workflows/verify.yml",
            "status": "completed",
            "conclusion": "success",
            "head_sha": sha,
            "event": "pull_request",
            "head_branch": "feature/test",
            "repository": {"full_name": REPO},
            "pull_requests": [{
                "number": 44,
                "head": {"sha": sha, "repo": {"full_name": REPO}},
                "base": {"ref": "main", "repo": {"full_name": REPO}},
            }],
        },
    }


def test_exact_pr_identity_contains_merge_ref_commit_run_and_attempt():
    result = resolve(valid_pr_event(), REPO)
    assert result["EXPECTED_IDENTITY"].endswith("@refs/pull/44/merge")
    assert result["EXPECTED_COMMIT"] == "a" * 40
    assert result["EXPECTED_RUN_ID"] == "9001"
    assert result["EXPECTED_RUN_ATTEMPT"] == "2"


@pytest.mark.parametrize("mutate", [
    lambda e: e["workflow_run"].update(conclusion="failure"),
    lambda e: e["workflow_run"].update(status="in_progress"),
    lambda e: e["workflow_run"].update(head_sha="bad"),
    lambda e: e["workflow_run"].update(id=True),
    lambda e: e["workflow_run"].update(run_attempt=0),
    lambda e: e["workflow"].update(path=".github/workflows/other.yml"),
    lambda e: e["workflow"].update(id=1),
    lambda e: e["workflow_run"].update(workflow_id=1),
    lambda e: e["workflow_run"].update(repository={"full_name": "attacker/fork"}),
    lambda e: e["workflow_run"].update(pull_requests=[]),
    lambda e: e["workflow_run"].update(pull_requests=[{}, {}]),
    lambda e: e["workflow_run"]["pull_requests"][0]["head"].update(sha="b" * 40),
    lambda e: e["workflow_run"]["pull_requests"][0]["head"].update(repo={"full_name": "attacker/fork"}),
    lambda e: e["workflow_run"]["pull_requests"][0]["base"].update(repo={"full_name": "attacker/fork"}),
    lambda e: e["workflow_run"]["pull_requests"][0]["base"].update(ref="release"),
])
def test_untrusted_or_ambiguous_workflow_events_fail_closed(mutate):
    event = valid_pr_event()
    mutate(event)
    with pytest.raises(ValueError):
        resolve(event, REPO)


def test_wrong_trigger_repository_fails_closed():
    with pytest.raises(ValueError):
        resolve(valid_pr_event(), "attacker/repo")


def test_main_push_uses_only_main_ref():
    event = valid_pr_event()
    run = event["workflow_run"]
    run.update(event="push", head_branch="main", head_repository={"full_name": REPO})
    run.pop("pull_requests")
    result = resolve(event, REPO)
    assert result["EXPECTED_IDENTITY"].endswith("@refs/heads/main")


def test_non_main_push_fails_closed():
    event = valid_pr_event()
    run = event["workflow_run"]
    run.update(event="push", head_branch="attacker-branch", head_repository={"full_name": REPO})
    run.pop("pull_requests")
    with pytest.raises(ValueError):
        resolve(event, REPO)


def test_missing_head_repository_on_main_fails_closed():
    event = valid_pr_event()
    run = event["workflow_run"]
    run.update(event="push", head_branch="main")
    run.pop("pull_requests")
    with pytest.raises(ValueError):
        resolve(event, REPO)
