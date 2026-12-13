import unittest
from pathlib import Path
from tools.apply_main_ruleset import build_payload, same_policy

ROOT = Path(__file__).resolve().parents[1]

class MainRulesetTests(unittest.TestCase):
    def setUp(self):
        import json
        self.manifest = json.loads((ROOT / "governance/vantage-main-ruleset.json").read_text())

    def test_exact_main_branch_and_required_checks(self):
        p = build_payload(self.manifest)
        self.assertEqual(p["conditions"]["ref_name"]["include"], ["refs/heads/main"])
        rule = next(x for x in p["rules"] if x["type"] == "required_status_checks")
        self.assertEqual({x["context"] for x in rule["parameters"]["required_status_checks"]}, set(self.manifest["required_status_checks"]))

    def test_enforcement_is_evaluate_not_active(self):
        self.assertEqual(build_payload(self.manifest)["enforcement"], "evaluate")

    def test_requires_pr_approval_codeowner_last_push_and_thread_resolution(self):
        rule = next(x for x in build_payload(self.manifest)["rules"] if x["type"] == "pull_request")["parameters"]
        self.assertEqual(rule["required_approving_review_count"], 1)
        for key in ("dismiss_stale_reviews_on_push", "require_code_owner_review", "require_last_push_approval", "required_review_thread_resolution"):
            self.assertTrue(rule[key])

    def test_no_bypass_actors(self):
        self.assertEqual(build_payload(self.manifest)["bypass_actors"], [])

    def test_existing_ruleset_must_match_exactly(self):
        p = build_payload(self.manifest)
        self.assertTrue(same_policy(p, p))
        altered = dict(p); altered["enforcement"] = "active"
        self.assertFalse(same_policy(altered, p))

if __name__ == "__main__":
    unittest.main()
