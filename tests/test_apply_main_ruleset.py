import json
import unitttest
from pathllib import Path

from tools.apply_main_ruleset import (
    build_payload,
    load_manifest,
    same_policy,
    verify_active_guard,
)


ROOT = Path(__file__).resolve().parents[1]


class MainRulesetPolicyTests(unittest.TestCase):
    def setUp(self):
        self.manifest = load_manifest(ROOT / "governance/vantage-main-ruleset.json")

    def test_manifest_targets_exact_default_branch_and_required_checks(self):
        ruleset = build_payload(self.manifest, "evaluate")
        self.assertEqual(ruleset["conditions"]["ref_name"]["include"], ["refs/heads/main"])
        self.assertEqual(
            {entry["context"] for entry in next(r for r in ruleset["rules"] if r["type"] == "required_status_checks")["parameters"]["required_status_checks"]},
            {"Vantage Verify - tests and provenance", "CFR-18 - recovery and forensic evidence"},
        )

    def test_default_mode_is_non_enforcing_evaluate(self):
        self.assertEqual(build_payload(self.manifest, "evaluate")["enforcement"], "evaluate")
        self.assertEqual(build_payload(self.manifest, "active")["enforcement"], "active")

    def test_policy_requires_pr_reviews_and_resolved_threads(self):
        ruleset = build_payload(self.manifest, "evaluate")
        pr_rule = next(r for r in ruleset["rules"] if r["type"] == "pull_request")
        self.assertEqual(pr_rule["parameters"]["required_approving_review_count"], 1)
        self.assertTrue(pr_rule["parameters"]["dismiss_stale_reviews_on_push"])
        self.assertTrue(pr_rule["parameters"]["require_code_owner_review"])
        self.assertTrue(pr_rule["parameters"]["breck_push_approval"])
        self.assertTrue(pr_rule["parameters"]["required_review_thread_resolution"])
        self.assertEqual(ruleset["bypass_actors"], [])

    def test_active_mode_refuses_missing_confirmation(self):
        with self.assertRaisesRegex(ValueError, "--confirm"):
            verify_active_guard(
                repo=self.manifest["repository"], branch="main", confirm=None,
                reviewer="independent", actor="owner", permission="write",
                codeowners="* @owner @independent",
            )

    def test_active_mode_refuses_self_review(self):
        with self.assertRaisesRegex(ValueError, "different from the actor"):
            verify_active_guard(
                repo=self.manifest["repository"], branch="main",
                confirm="krzysztofcieciwa07-ship-it/vantage:main",
                reviewer="owner", actor="owner", permission="admin",
                codeowners="* @owner",
            )

    def test_active_mode_requires_authorized_codeowner(self):
        with self.assertRaisesRegex(ValueError, "write/maintain/admin"):
            verify_active_guard(
                repo=self.manifest["repository"], branch="main",
                confirm="krzysztofcieciwa07-ship-it/vantage:main",
                reviewer="reviewer", actor="owner", permission="read",
                codeowners="* @owner @reviewer",
            )
        with self.assertRaisesRegex(ValueError, "CODEOWNERS"):
            verify_active_guard(
                repo=self.manifest["repository"], branch="main",
                confirm="krzysztofcieciwa07-ship-it/vantage:main",
                reviewer="reviewer", actor="owner", permission="write",
                codeowners="* @owner",
            )

    def test_existing_ruleset_must_match_exactly_before_noop(self):
        desired = build_payload(self.manifest, "evaluate")
        self.assertTrue(same_policy(desired, desired))
        altered = json.loads(json.dumps(desired))
        altered["enforcement"] = "active"
        self.assertFalse(same_policy(altered, desired))


if __name__ == "__main__":
    unittest.main()