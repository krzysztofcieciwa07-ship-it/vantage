#!/usr/bin/env python3
"""Create the Vantage main-branch ruleset in evaluate mode; dry-run is default."""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com"

def build_payload(manifest):
    branch = manifest["default_branch"]
    return {
        "name": manifest["ruleset_name"],
        "target": "branch",
        "enforcement": "evaluate",  # Never activate enforcement from this bootstrap.
        "bypass_actors": [],
        "conditions": {"ref_name": {"include": [f"refs/heads/{branch}"], "exclude": []}},
        "rules": [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {"type": "pull_request", "parameters": manifest["pull_request"]},
            {"type": "required_status_checks", "parameters": {
                "strict_required_status_checks_policy": True,
                "required_status_checks": [{"context": c} for c in manifest["required_status_checks"]],
            }},
        ],
    }

def request(token, method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        "Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            raw = res.read()
            return json.loads(raw) if raw else None
    except (urllib.error.HTTPError, urllib.error.URLError) as exc:
        detail = exc.read().decode(errors="replace") if isinstance(exc, urllib.error.HTTPError) else str(exc)
        raise RuntimeError(f"GitHub API request failed: {detail}") from exc

def same_policy(current, desired):
    fields = ("name", "target", "enforcement", "bypass_actors", "conditions", "rules")
    return all(current.get(k) == desired.get(k) for k in fields)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", default="governance/vantage-main-ruleset.json")
    p.add_argument("--repository", default="krzysztofcieciwa07-ship-it/vantage")
    p.add_argument("--branch", default="main")
    p.add_argument("--apply", action="store_true", help="create evaluate ruleset; default is dry-run")
    p.add_argument("--confirm", help="required for apply: owner/repo:branch")
    p.add_argument("--token-env", default="GH_TOKEN")
    a = p.parse_args()
    try:
        manifest = json.loads(Path(a.manifest).read_text(encoding="utf-8"))
        if a.repository != manifest["repository"] or a.branch != manifest["default_branch"]:
            raise ValueError("repository/branch does not match the reviewed manifest")
        if not manifest["required_status_checks"] or len(set(manifest["required_status_checks"])) != len(manifest["required_status_checks"]):
            raise ValueError("required status checks must be non-empty and unique")
        payload = build_payload(manifest)
        if not a.apply:
            print(json.dumps({"mode": "DRY_RUN", "payload": payload}, indent=2, sort_keys=True))
            return 0
        if a.confirm != f"{a.repository}:{a.branch}":
            raise ValueError(f"apply requires --confirm {a.repository}:{a.branch}")
        token = os.environ.get(a.token_env, "").strip()
        if not token:
            raise ValueError(f"missing {a.token_env}; token needs repository Administration:write")
        owner, name = a.repository.split("/", 1)
        repo = request(token, "GET", f"/repos/{owner}/{name}")
        if repo.get("default_branch") != a.branch:
            raise ValueError("GitHub default branch changed; refusing to apply")
        request(token, "GET", f"/repos/{owner}/{name}/branches/{a.branch}")
        current = request(token, "GET", f"/repos/{owner}/{name}/rulesets?includes_parents=false")
        matches = [x for x in current if x.get("name") == manifest["ruleset_name"]]
        if len(matches) > 1:
            raise ValueError("multiple managed rulesets exist; manual reconciliation required")
        if matches:
            detail = request(token, "GET", f"/repos/{owner}/{name}/rulesets/{matches[0]['id']}?includes_parents=false")
            if not same_policy(detail, payload):
                raise ValueError("same-name ruleset differs; refusing to overwrite or weaken it")
            print(json.dumps({"mode": "NO_OP_ALREADY_MATCHES", "id": detail["id"]}, indent=2))
            return 0
        created = request(token, "POST", f"/repos/{owner}/{name}/rulesets", payload)
        rid = created.get("id")
        if not rid:
            raise RuntimeError("GitHub create response had no ruleset ID")
        readback = request(token, "GET", f"/repos/{owner}/{name}/rulesets/{rid}?includes_parents=false")
        if not same_policy(readback, payload):
            raise RuntimeError("ruleset read-back mismatch")
        print(json.dumps({"mode": "CREATED_AND_VERIFIED", "id": rid, "ruleset": readback}, indent=2))
        return 0
    except (ValueError, RuntimeError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
