import pytest

from tools.provenance_identity import resolve

REPO = "krzysztofcieciwa07-ship-it/vantage"
SHA = "f" * 40
WORKFLOW_ID = 362293558
WORKFLOW_PATH = ".github/workflows/verify.yml"


def event(kind="pull_request", prs=None, branch="feature/harden"):
    return {
        "repository": {"full_name": REPO},
        "workflow": {
            "id": WORKFLOW_ID,
            "name": "Vantage Verify",
            "path": WORKFLOW_PATH,
        },
        "workflow_run": {
            "repository": {"full_name": REPO},
            "workflow_id": WORKFLOW_ID,
            "name": "Vantage Verify",
            "path": WORKFLOW_PATH,
            "status": "completed",
            "conclusion": "success",
            "event": kind,
            "head_sha": SHA,
            "head_branch": branch,
            "id": 40968975127,
            "run_attempt": 1,
            "pull_requests": [{"number": 8}] if prs is None else prs,
        },
    }


def test_pull_request_identity_is_exact():
    result = resolve(event(), REPO)
    assert result == {
        "EXPECTED_IDENTITY": (
            f"https://github.com/{REPO}/{WORKFLOW_PATH}@refs/pull/8/merge"
        ),
        "EXPECTED_COMMIT": SHA,
        "EXPECTED_RUN_ID": "40968975127",
        "EXPECTED_RUN_ATTEMPT": "1",
    }


@pytest.mark.parametrize("kind", ["push", "workflow_dispatch"])
def test_direct_main_identity_is_exact(kind):
    result = resolve(event(kind, [], "main"), REPO)
    assert result["EXPECTED_IDENTITY"].endswith("@refs/heads/main")


@pytest.mark.parametrize(
    "change",
    [
        {"name": "Another workflow"},
        {"path": ".github/workflows/other.yml"},
        {"workflow_id": WORKFLOW_ID + 1},
        {"status": "in_progress"},
        {"conclusion": "failure"},
        {"head_sha": "0" * 39},
        {"id": 0},
        {"run_attempt": 0},
    ],
)
def test_wrong_or_incomplete_run_metadata_fails_closed(change):
    payload = event()
    payload["workflow_run"].update(change)
    with pytest.raises(ValueError):
        resolve(payload, REPO)


def test_wrong_workflow_object_fails_closed():
    payload = event()
    payload["workflow"]["id"] = WORKFLOW_ID + 1
    with pytest.raises(ValueError):
        resolve(payload, REPO)


@pytest.mark.parametrize(
    "prs",
    [
        [],
        [{"number": 8}, {"number": 9}],
        [{"number": "8"}],
        [{"number": 0}],
    ],
)
def test_missing_ambiguous_or_invalid_pr_linkage_fails_closed(prs):
    with pytest.raises(ValueError):
        resolve(event("pull_request", prs), REPO)


def test_pr_head_commit_mismatch_fails_closed():
    payload = event("pull_request", [{"number": 8, "head": {"sha": "0" * 40}}])
    with pytest.raises(ValueError):
        resolve(payload, REPO)


def test_non_main_direct_event_fails_closed():
    with pytest.raises(ValueError):
        resolve(event("push", [], "untrusted-branch"), REPO)


def test_wrong_repository_fails_closed():
    with pytest.raises(ValueError):
        resolve(event(), "another-owner/repo")


def test_unsupported_event_fails_closed():
    with pytest.raises(ValueError):
        resolve(event("repository_dispatch", []), REPO)


def test_independent_workflow_checks_out_main_before_download():
    from pathlib import Path

    workflow = (
        Path(__file__).resolve().parents[1]
        / ".github"
        / "workflows"
        / "provenance-independent.yml"
    ).read_text(encoding="utf-8")
    checkout = workflow.index("Checkout trusted verifier from default branch")
    download = workflow.index("Download evidence artifact from completed run")
    assert checkout < download
    assert "ref: main" in workflow
    assert "persist-credentials: false" in workflow


def test_workflow_binds_source_run_attempt():
    from pathlib import Path

    workflow = (
        Path(__file__).resolve().parents[1]
        / ".github"
        / "workflows"
        / "verify.yml"
    ).read_text(encoding="utf-8")
    assert 'echo "run_attempt=${GITHUB_RUN_ATTEMPT}"' in workflow
    assert "tools/verify_run_invocation.py" in workflow
    assert '"$GITHUB_RUN_ID"' in workflow
    assert '"$GITHUB_RUN_ATTEMPT"' in workflow
