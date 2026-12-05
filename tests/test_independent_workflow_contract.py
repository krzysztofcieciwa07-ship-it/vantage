from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "provenance-independent.yml"


def test_independent_verifier_checks_out_event_pinned_default_branch_before_artifact_download():
    text = WORKFLOW.read_text(encoding="utf-8")
    checkout = text.index("      - name: Checkout trusted verifier at event-pinned default-branch SHA")
    download = text.index("      - name: Download evidence artifact from exact completed run")
    assert checkout < download
    assert "ref: ${{ github.sha }}" in text
    assert "persist-credentials: false" in text
    assert "ref: main" not in text
    assert "ref: ${{ github.event.workflow_run.head_sha }}" not in text


def test_independent_verifier_resolves_event_identity_before_download():
    text = WORKFLOW.read_text(encoding="utf-8")
    resolve = text.index("python tools/provenance_identity.py")
    download = text.index("      - name: Download evidence artifact from exact completed run")
    assert resolve < download


def test_independent_verifier_checks_effective_active_rules_before_artifact_download():
    text = WORKFLOW.read_text(encoding="utf-8")
    active_rules = text.index("python tools/verify_active_rules.py")
    download = text.index("      - name: Download evidence artifact from exact completed run")
    assert "/rules/branches/main" in text
    assert active_rules < download


def test_independent_verifier_checks_run_attempt_and_certificate_invocation():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert 'grep -qx "run_attempt=$EXPECTED_RUN_ATTEMPT"' in text
    assert "python tools/verify_run_invocation.py" in text
    assert text.index("cosign verify-blob") < text.index("python tools/verify_run_invocation.py")


def test_independent_verifier_is_read_only():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "actions: read" in text
    assert "contents: read" in text
    assert "contents: write" not in text


def test_independent_workflow_only_accepts_direct_main_runs():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "github.event.workflow_run.event == 'push'" in text
    assert "github.event.workflow_run.event == 'workflow_dispatch'" in text
    assert "github.event.workflow_run.head_branch == 'main'" in text
    assert "event == 'pull_request'" not in text


def test_source_evidence_records_run_attempt_before_signing():
    verify_workflow = ROOT / ".github" / "workflows" / "verify.yml"
    text = verify_workflow.read_text(encoding="utf-8")
    run_attempt = text.index('echo "run_attempt=${GITHUB_RUN_ATTEMPT}"')
    anchor = text.index("python tools/provenance_anchor.py build")
    assert run_attempt < anchor


def test_source_commit_must_be_in_captured_main_history():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "fetch-depth: 0" in text
    assert 'git cat-file -e "${EXPECTED_SOURCE_COMMIT}^{commit}"' in text
    assert 'git merge-base --is-ancestor "$EXPECTED_SOURCE_COMMIT" "$GITHUB_SHA"' in text


def test_independent_provenance_requires_default_branch_protection():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert 'test "$GITHUB_REF_PROTECTED" = "true"' in text
    assert "BLOCKED: default branch has no configured protection or ruleset" in text


def test_required_ci_job_names_are_unique_and_stable():
    verify = (ROOT / ".github" / "workflows" / "verify.yml").read_text(encoding="utf-8")
    cfr18 = (ROOT / ".github" / "workflows" / "cfr18.yml").read_text(encoding="utf-8")
    assert "vantage_verify:" in verify
    assert "name: Vantage Verify - tests and provenance" in verify
    assert "cfr18_forensic:" in cfr18
    assert "name: CFR-18 - recovery and forensic evidence" in cfr18


def test_cfr18_push_runs_only_on_main_and_pr_events_remain_enabled():
    text = (ROOT / ".github" / "workflows" / "cfr18.yml").read_text(encoding="utf-8")
    assert text.index("push:") < text.index("branches: [main]") < text.index("paths:")
    assert "pull_request:" in text
    assert "types: [opened, synchronize, reopened, ready_for_review]" in text
