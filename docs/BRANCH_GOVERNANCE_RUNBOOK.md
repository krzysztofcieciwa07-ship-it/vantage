# Vantage main branch governance — operator runbook

## Verified baseline (2026-12-05)

- Repository: `krzysztofcieciwa07-ship-it/vantage`.
- Default branch: `main`, SHA `991445100a3ddfae85bef0d0f9f7680373658d5f`.
- GitHub reported 40 branches; 0 were protected.
- Repository rulesets: empty.
- `.github/CODEOWNERS` assigns all paths only to `@krzysztofcieciwa07-ship-it`.
- Exact PR #47 check contexts: `Vantage Verify - tests and provenance` and `CFR-18 - recovery and forensic evidence`.

## Why enforcement starts in evaluate mode

The only current CODEOWNER is the repository owner. Activating mandatory CODEOWNER review before onboarding a distinct trusted reviewer would make owner-authored PRs unmergeable. The bootstrap script therefore supports **evaluate mode only**. It does not contain an `active` option and cannot switch enforcement on.

## Dry-run (safe default)

```bash
python tools/apply_main_ruleset.py
```

This prints the intended ruleset payload and does not access GitHub or change settings.

## Apply the evaluate ruleset

Use a fine-grained personal access token or GitHub App token with repository `Administration: write`. Never paste the token into chat or commit it.

```bash
export GH_TOKEN='...'
python tools/apply_main_ruleset.py --apply --confirm 'krzysztofcieciwa07-ship-it/vantage:main'
```

The script verifies the repository default branch, creates only the named ruleset if absent, performs a read-back, and refuses to overwrite an existing same-name ruleset that differs. It does not delete or weaken existing rulesets.

## Promote to active — manual owner action after independent reviewer onboarding

1. Add a second trusted collaborator with `write`, `maintain` or `admin` permission.
2. Add that collaborator to `.github/CODEOWNERS` for the relevant critical paths.
3. Confirm the reviewer is not the author/actor applying the ruleset.
4. Confirm required CI contexts are available and stable on PRs.
5. In GitHub repository Settings → Rules → Rulesets, edit `AFE-main-protection-v1` and change enforcement from `Evaluate` to `Active`.
6. Read back the stored and effective ruleset through the GitHub API and archive the complete JSON response.

Do not activate until the independent reviewer and CODEOWNERS entry exist. Do not configure bypass actors.

## Required policy

- Exact ref: `refs/heads/main` only.
- No bypass actors.
- Require PR, one independent approval, CODEOWNER review, stale approval dismissal, last-push approval, and resolved review threads.
- Require exact CI contexts:
  - `Vantage Verify - tests and provenance`
  - `CFR-18 - recovery and forensic evidence`
- Block deletion and non-fast-forward updates.
- Require strict status checks against latest base.

## Acceptance tests after activation

- A direct push to `main` is rejected.
- A PR without an independent approval is blocked.
- A PR without CODEOWNER approval is blocked.
- An unresolved review thread blocks merge.
- Missing/queued/pending/skipped/failing required CI blocks merge.
- Force-push and branch deletion are rejected.
- A protected-main push produces an independent provenance result.

**Important:** this script and runbook prepare the change; they do not prove that the ruleset was applied. Do not merge PR #47 or deploy Vantage until active protection and an independent reviewer are in place.
