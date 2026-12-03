import pytest
from tools.provenance_identity import resolve

REPO = "krzysztofcieciwa07-ship-it/vantage"
SHA = "f" * 40


def event(kind="pull_request", prs=None, branch="feature/harden"):
    return {
        "repository": {"full_name": REPO},
        "workflow_run": {
            "repository": {"full_name": REPO},
            "head_repository": {"full_name": REPO},
            "name": "Vantage Verify",
            "path": ".github/workflows/verify.yml",
            "status": "completed",
            "conclusion": "success",
            "event": kind,
            "head_sha": SHA,
            "head_branch": branch,
            "id": 40968975127,
            "run_attempt": 2,
            "pull_requests": [{"number": 8, "head": {"sha": SHA}}] if prs is None else prs,
        },
    }


def test_pull_request_identity_is_bound_to_exact_head_and_run():
    result = resolve(event(), REPO)
    assert result == {
        "EXPECTED_IDENTITY": f"https://github.com/{REPO}/.github/workflows/verify.yml@refs/pull/8/merge",
        "EXPECTED_COMMIT": SHA,
        "EXPECTED_RUN_ID": "40968975127",
        "EXPECTED_RUN_ATTEMPT": "2",
    }


def test_main_push_identity_is_exact():
    assert resolve(event("push", [], "main"), REPO)["EXPECTED_IDENTITY"].endswith("@refs/heads/main")


def test_main_dispatch_identity_is_exact():
    assert resolve(event("workflow_dispatch", [], "main"), REPO)["EXPECTED_IDENTITY"].endswith("@refs/heads/main")


@pytest.mark.parametrize("payload", [
    event("pull_request", []),
    event("pull_request", [{"number": 8, "head": {"sha": SHA}}, {"number": 9, "head": {"sha": SHA}}]),
    event("pull_request", [{"number": "8", "head": {"sha": SHA}}]),
    event("pull_request", [{"number": 8, "head": {"sha": "0" * 40}}]),
    event("push", [], "feature/untrusted"),
    event("workflow_dispatch", [], "feature/untrusted"),
    event("schedule", [], "main"),
])
def test_ambiguous_or_unsupported_context_fails_closed(payload):
    with pytest.raises(ValueError):
        resolve(payload, REPO)


def test_wrong_or_fork_repository_fails_closed():
    wrong = event()
    wrong["workflow_run"]["head_repository"]["full_name"] = "attacker/fork"
    with pytest.raises(ValueError):
        resolve(wrong, REPO)
    with pytest.raises(ValueError):
        resolve(event(), "another-owner/repo")


def test_untrusted_or_incomplete_workflow_run_fails_closed():
    for change in (
        {"name": "Not Vantage Verify"},
        {"path": ".github/workflows/other.yml"},
        {"conclusion": "failure"},
        {"status": "in_progress"},
        {"head_sha": "f" * 39},
        {"id": 0},
        {"run_attempt": 0},
    ):
        payload = event()
        payload["workflow_run"].update(change)
        with pytest.raises(ValueError):
            resolve(payload, REPO)


def test_independent_verifier_checks_out_trusted_main_before_artifact_download():
    from pathlib import Path
    workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows"
                / "provenance-independent.yml").read_text(encoding="utf-8")
    checkout = workflow.index("      - name: Checkout trusted verifier from default branch")
    download = workflow.index("      - name: Download evidence artifact from completed run")
    assert checkout < download
    assert "persist-credentials: false" in workflow
    assert "ref: main" in workflow


def test_run_invocation_parser_runs_only_after_cosign_verification():
    from pathlib import Path
    workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows"
                / "provenance-independent.yml").read_text(encoding="utf-8")
    cosign = workflow.index("cosign verify-blob")
    parser = workflow.index("python tools/verify_run_invocation.py")
    assert cosign < parser
