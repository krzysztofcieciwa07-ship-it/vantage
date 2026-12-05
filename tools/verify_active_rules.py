"""Require the effective active protection rules for Vantage main.

GITHUB_REF_PROTECTED reports configured protection/rulesets, not necessarily
active enforcement. This checker consumes the GitHub "Get rules for a branch"
response, which excludes rulesets in evaluate/disabled mode.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

EXPECTED_CHECKS = {
    "Vantage Verify - tests and provenance",
    "CFR-18 - recovery and forensic evidence",
}
GITHUB_ACTIONS_INTEGRATION_ID = 15368
REQUIRED_SIMPLE_RULES = {"deletion", "non_fast_forward"}


def _rules_of_type(rules: list[dict[str, Any]], rule_type: str) -> list[dict[str, Any]]:
    return [rule for rule in rules if isinstance(rule, dict) and rule.get("type") == rule_type]


def validate_active_rules(rules: Any) -> None:
    if not isinstance(rules, list):
        raise ValueError("ACTIVE_RULES_RESPONSE_INVALID")

    if not rules:
        raise ValueError("MAIN_HAS_NO_EFFECTIVE_ACTIVE_RULES")

    for rule_type in REQUIRED_SIMPLE_RULES:
        if not _rules_of_type(rules, rule_type):
            raise ValueError(f"ACTIVE_RULE_MISSING:{rule_type}")

    pull_request_rules = _rules_of_type(rules, "pull_request")
    pull_request_ok = False
    for rule in pull_request_rules:
        params = rule.get("parameters")
        if not isinstance(params, dict):
            continue
        approval_count = params.get("required_approving_review_count")
        if (
            type(approval_count) is int
            and approval_count >= 1
            and params.get("dismiss_stale_reviews_on_push") is True
            and params.get("require_code_owner_review") is True
            and params.get("require_last_push_approval") is True
            and params.get("required_review_thread_resolution") is True
        ):
            pull_request_ok = True
            break
    if not pull_request_ok:
        raise ValueError("ACTIVE_PULL_REQUEST_REVIEW_POLICY_INCOMPLETE")

    status_rules = _rules_of_type(rules, "required_status_checks")
    status_policy_ok = False
    for rule in status_rules:
        params = rule.get("parameters")
        if not isinstance(params, dict) or params.get("strict_required_status_checks_policy") is not True:
            continue
        checks = params.get("required_status_checks")
        if not isinstance(checks, list):
            continue
        contexts_from_github_actions = {
            item.get("context")
            for item in checks
            if (
                isinstance(item, dict)
                and isinstance(item.get("context"), str)
                and type(item.get("integration_id")) is int
                and item.get("integration_id") == GITHUB_ACTIONS_INTEGRATION_ID
            )
        }
        if EXPECTED_CHECKS <= contexts_from_github_actions:
            status_policy_ok = True
            break
    if not status_policy_ok:
        raise ValueError("ACTIVE_REQUIRED_STATUS_CHECK_POLICY_INCOMPLETE")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rules", type=Path, required=True, help="JSON response from GitHub Get rules for a branch")
    args = parser.parse_args()
    try:
        raw = args.rules.read_bytes()
        if not raw or len(raw) > 1024 * 1024:
            raise ValueError("ACTIVE_RULES_RESPONSE_SIZE_INVALID")
        payload = json.loads(raw.decode("utf-8"))
        validate_active_rules(payload)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        parser.exit(1, f"BLOCKED: {exc}\n")
    print("ACTIVE_MAIN_RULES: PASS")


if __name__ == "__main__":
    main()
