from tools.verify_active_rules import (
    EXPECTED_CHECKS,
    GITHUB_ACTIONS_INTEGRATION_ID,
    validate_active_rules,
)
import pytest


def _valid_rules():
    return [
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {
            "type": "pull_request",
            "parameters": {
                "required_approving_review_count": 1,
                "dismiss_stale_reviews_on_push": True,
                "require_code_owner_review": True,
                "require_last_push_approval": True,
                "required_review_thread_resolution": True,
            },
        },
        {
            "type": "required_status_checks",
            "parameters": {
                "strict_required_status_checks_policy": True,
                "required_status_checks": [
                    {"context": name, "integration_id": GITHUB_ACTIONS_INTEGRATION_ID}
                    for name in sorted(EXPECTED_CHECKS)
                ],
            },
        },
    ]


def test_accepts_complete_effective_active_main_policy():
    validate_active_rules(_valid_rules())


@pytest.mark.parametrize("rules", [None, {}, [], "not-json-rules"])
def test_rejects_missing_or_invalid_active_rules_response(rules):
    with pytest.raises(ValueError):
        validate_active_rules(rules)


def test_rejects_evaluate_only_or_incomplete_policy_as_no_active_rules():
    with pytest.raises(ValueError, match="MAIN_HAS_NO_EFFECTIVE_ACTIVE_RULES"):
        validate_active_rules([])


@pytest.mark.parametrize("missing", ["deletion", "non_fast_forward"])
def test_rejects_missing_branch_integrity_rule(missing):
    rules = [rule for rule in _valid_rules() if rule["type"] != missing]
    with pytest.raises(ValueError, match=f"ACTIVE_RULE_MISSING:{missing}"):
        validate_active_rules(rules)


@pytest.mark.parametrize(
    "field,value",
    [
        ("dismiss_stale_reviews_on_push", False),
        ("require_code_owner_review", False),
        ("require_last_push_approval", False),
        ("required_review_thread_resolution", False),
        ("required_approving_review_count", 0),
    ],
)
def test_rejects_weak_pull_request_policy(field, value):
    rules = _valid_rules()
    pr_rule = next(rule for rule in rules if rule["type"] == "pull_request")
    pr_rule["parameters"][field] = value
    with pytest.raises(ValueError, match="ACTIVE_PULL_REQUEST_REVIEW_POLICY_INCOMPLETE"):
        validate_active_rules(rules)


def test_rejects_non_strict_or_missing_required_ci_contexts():
    rules = _valid_rules()
    status_rule = next(rule for rule in rules if rule["type"] == "required_status_checks")
    status_rule["parameters"]["strict_required_status_checks_policy"] = False
    with pytest.raises(ValueError, match="ACTIVE_REQUIRED_STATUS_CHECK_POLICY_INCOMPLETE"):
        validate_active_rules(rules)

    rules = _valid_rules()
    status_rule = next(rule for rule in rules if rule["type"] == "required_status_checks")
    status_rule["parameters"]["required_status_checks"].pop()
    with pytest.raises(ValueError, match="ACTIVE_REQUIRED_STATUS_CHECK_POLICY_INCOMPLETE"):
        validate_active_rules(rules)



@pytest.mark.parametrize("integration_id", [None, 0, 1, "15368", True])
def test_rejects_required_status_checks_not_bound_to_github_actions(integration_id):
    rules = _valid_rules()
    status_rule = next(rule for rule in rules if rule["type"] == "required_status_checks")
    status_rule["parameters"]["required_status_checks"][0]["integration_id"] = integration_id
    with pytest.raises(ValueError, match="ACTIVE_REQUIRED_STATUS_CHECK_POLICY_INCOMPLETE"):
        validate_active_rules(rules)
