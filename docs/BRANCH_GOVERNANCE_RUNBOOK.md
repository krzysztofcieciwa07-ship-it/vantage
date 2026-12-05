# Vantage main branch governance — operator runbook

## Current verified baseline (2026-12-05)

- Repository: `krzysztofcieciwa07-ship-it/vantage`.
- Default branch: `main`, SHA `991445100a3ddfae85bef0d0f9f7680373658d5f`.
- Branches reported by GitHub: 40; protected: 0.
- Repository rulesets: empty.
- `.github/CODEOWNERS` currently assigns all paths only to `@krzysztofcieciwa07-ship-it`.
- Required checks on PR #47 use the exact job contexts `Vantage Verify - tests and provenance` and `CFR-18 - recovery and forensic evidence`.

## Why this starts in evaluate mode

The only current CODEOWNER is the repository owner. Enabling mandatory CODEOWNER review before adding a distinct trusted reviewer would make ordinary owner-authored PRs unmergeable. The first ruleset application is therefore `evaluate`, which reports rule violations without enforcing them. Do not switch to `active` until a second trusted collaborator with write/maintain/admin permission has been added to `.github/CODEOWNERS` and independently verified.

## Dry-run (safe default)

```bash
python tools/apply_main_ruleset.py
```

This prints the ruleset payload and does not access GitHub or change settings.

## Apply evaluate ruleset

Use a fine-grained personal access token or GitHub App token with repository `Administration: write` permission. Never paste the token into chat or commit it.

```bash
export GH_TOKEN='...'
python tools/apply_main_ruleset.py --apply --enforcement evaluate
```

The script verifies the repository's current default branch, creates only the named ruleset if absent, performs a read-back, and refuses to overwrite an existing same-name ruleset that differs. It does not delete or weaken existing rulesets.

## Promote to active — only after independent reviewer onboarding

1. Add a second trusted collaborator with write/maintain/admin permission.
2. Add that collaborator to `.github/CODEOWNERS` for the relevant paths.
3. Confirm the collaborator is not the actor applying the ruleset.
4. Confirm the required CI contexts are available and stable.
5. Run:

```bash
python tools/apply_main_ruleset.py \
  --apply \
  --enforcement active \
  --independent-reviewer SECOND_REVIEWER_LOGIN \
  --confirm 'krzysztofcieciwa07-ship-it/vantage:main'
```

The script fails closed if the confirmation is missing, the reviewer is the actor, the reviewer lacks write-level permission, or they are absent from CODEOWNERS.

## Required policy

- Exact ref: `refs/heads/main` only.
- No bypass actors.
- Require PR, one independent approval, CODEOWNER review, stale approval dismissal, last-push approval, and resolved review threads.
- Require exact CI contexts:
  - `Vantage Verify - tests and provenance`
  - `CFR-18 - recovery and forensic evidence`
- Block deletion and non-fast-forward updates.
- Require strict status checks against latest base.

## Important

This runbook and script prepare the change; they do not prove the ruleset has been applied. Record the created ruleset ID and full read-back JSON after the owner executes the apply command. Then test that direct push, missing approval, unresolved threads, and failed/missing CI are blocked. Do not merge PR #47 until the active ruleset and independent reviewer are in place.
