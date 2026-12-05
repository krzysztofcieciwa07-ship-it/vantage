#!/usr/bin/env python3
"""Create the Vantage main-branch ruleset; dry-run is the default."""
import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.github.com"


def gh(token, method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        "Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json",
        "User-Agent": "AFE-Repository-Governance"})
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            raw = res.read()
            return json.loads(raw) if raw else None
    except (urllib.error.HTTPError, urllib.error.URLError) as exc:
        detail = exc.read().decode(errors="replace") if isinstance(exc, urllib.error.HTTPError) else str(exc)
        raise RuntimeError(f"GitHub API request failed: {detail}") from exc


def load_manifest(path):
    m = json.loads(Path(path).read_text(encoding="utf-8"))
    required = ("repository", "default_branch", "ruleset_name", "required_status_checks", "pull_request")
    if any(k not in m for k in required):
        raise ValueError("manifest is missing required fields")
    checks = m["required_status_checks"]
    if not isinstance(checks, list) or not checks or len(set(checks)) != len(checks) or any(not isinstance(x, str) or not x.strip() for x in checks):
        raise ValueError("required_status_checks must be a non-empty unique list of names")
    return m


def build_payload(m, enforcement):
    branch = m["default_branch"]
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", branch) or branch.startswith("/") or ".." in branch.split("/"):
        raise ValueError("invalid default branch in manifest")
    return {
        "name": m["ruleset_name"], "target": "branch", "enforcement": enforcement, "bypass_actors": [],
        "conditions": {"ref_name": {"include": [f"refs/heads/{branch}"], "exclude": []}},
        "rules": [
            {"type": "deletion"}, {"type": "non_fast_forward"},
            {"type": "pull_request", "parameters": m["pull_request"]},
            {"type": "required_status_checks", "parameters": {
                "strict_required_status_checks_policy": True,
                "required_status_checks": [{"context": c} for c in m["required_status_checks"]]}}
        ]}


def verify_active_guard(repo, branch, confirm, reviewer, actor, permission, codeowners):
    if confirm != f"{repo}:{branch}":
        raise ValueError(f"active mode requires --confirm {repo}:{branch}")
    reviewer = (reviewer or "").lstrip("@")
    if not reviewer or reviewer.casefold() == actor.casefold():
        raise ValueError("active mode requires an independent reviewer, different from the actor")
    if permission not in {"write", "maintain", "admin"}:
        raise ValueError("independent reviewer must have write/maintain/admin permission")
    owners = {x.casefold() for x in re.findall(r"(?<![\w-])@([A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)(?![\w-])", codeowners)}
    if reviewer.casefold() not in owners:
        raise ValueError("independent reviewer must be present in .github/CODEOWNERS")


def same_policy(existing, desired):
    fields = ("name", "target", "enforcement", "bypass_actors", "conditions", "rules")
    return all(existing.get(k) == desired.get(k) for k in fields)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", default="governance/vantage-main-ruleset.json")
    p.add_argument("--repository", default="krzysztofcieciwa07-ship-it/vantage")
    p.add_argument("--branch")
    p.add_argument("--enforcement", choices=("evaluate", "active"), default="evaluate")
    p.add_argument("--apply", action="store_true", help="create ruleset; otherwise print dry-run only")
    p.add_argument("--confirm", help="required for active mode: owner/repo:branch")
    p.add_argument("--independent-reviewer", help="distinct CODEOWNER with write-level permission")
    p.add_argument("--token-env", default="GH_TOKEN")
    a = p.parse_args()
    try:
        m = load_manifest(a.manifest)
        if a.repository != m["repository"] or (a.branch and a.branch != m["default_branch"]):
            raise ValueError("repository/branch does not match the reviewed manifest")
        branch = m["default_branch"]
        payload = build_payload(m, a.enforcement)
        if not a.apply:
            print(json.dumps({"mode": "DRY_RUN", "payload": payload}, indent=2, sort_keys=True))
            return 0
        token = os.environ.get(a.token_env, "").strip()
        if not token:
            raise ValueError(f"missing {a.token_env}; token needs repository Administration:write")
        owner, name = a.repository.split("/", 1)
        actor = gh(token, "GET", "/user").get("login", "")
        repo_data = gh(token, "GET", f"/repos/{owner}/{name}")
        if repo_data.get("default_branch") != branch:
            raise ValueError("GitHub default branch changed; refusing to apply")
        gh(token, "GET", f"/repos/{owner}/{name}/branches/{urllib.parse.quote(branch, safe='')}")
        if a.enforcement == "active":
            reviewer = (a.independent_reviewer or "").lstrip("@")
            if not reviewer:
                raise ValueError("active mode requires --independent-reviewer")
            perm = gh(token, "GET", f"/repos/{owner}/{name}/collaborators/{urllib.parse.quote(reviewer, safe='')}/permission").get("permission")
            co = gh(token, "GET", f"/repos/{owner}/{name}/contents/.github/CODEOWNERS?ref={urllib.parse.quote(branch, safe='')}")
            codeowners = base64.b64decode(co.get("content", "")).decode()
            verify_active_guard(a.repository, branch, a.confirm, reviewer, actor, perm, codeowners)
        existing = gh(token, "GET", f"/repos/{owner}/{name}/rulesets?includes_parents=false")
        matches = [x for x in existing if x.get("name") == m["ruleset_name"]]
        if len(matches) > 1:
            raise ValueError("multiple managed rulesets found; manual reconciliation required")
        if matches:
            detail = gh(token, "GET", f"/repos/{owner}/{name}/rulesets/{matches[0]['id']}?includes_parents=false")
            if not same_policy(detail, payload):
                raise ValueError("same-name ruleset differs; refusing to overwrite or weaken it")
            print(json.dumps({"mode": "NO_OP_ALREAGY_MATCHES", "id": detail["id"]}, indent=2))
            return 0
        created = gh(token, "POST", f"/repos/{owner}/{name}/rulesets", payload)
        rid = created.get("id")
        if not rid:
            raise RuntimeError("create response had no ruleset ID")
        readback = gh(token, "GET", f"/repos/{owner}/{name}/rulesets/{rid}?includes_parents=false")
        if not same_policy(readback, payload):
            raise RuntimeError("ruleset read-back differs from requested payload")
        print(json.dumps({"mode": "CREATED_AND_VERIFIED", "id": rid, "ruleset": readback}, indent=2))
        return 0
    except (ValueError, RuntimeError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
