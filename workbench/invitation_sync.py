"""Synchronize one dedicated Cloudflare Access policy, never the account (ADR-0035)."""

from contextlib import closing
from http.client import HTTPSConnection, HTTPException
import json
import re
from uuid import UUID

from .invitations import address


class SyncError(Exception):
    """Fixed UI codes only. Never echo server output, addresses or credentials."""


def require(ok):
    if not ok:
        raise SyncError("conflict")


class Cloud:
    def __init__(self, ids, token):
        if not re.fullmatch("[A-Za-z0-9_-]{24,250}", token):
            raise SyncError("credential")
        self.token = token
        self.account = ids["account"]
        require(re.fullmatch("[a-f0-9]{32}", self.account))
        self.app = str(UUID(ids["application"]))
        self.policy = str(UUID(ids["policy"]))

    def api(self, path, payload=None):
        url = f"/client/v4/accounts/{self.account}/access/{path}"
        headers = {"Authorization": "Bearer " + self.token, "Content-Type": "application/json"}
        try:
            with closing(HTTPSConnection("api.cloudflare.com", timeout=10)) as client:
                client.request("PUT" if payload else "GET", url,
                               json.dumps(payload).encode() if payload else None, headers)
                with client.getresponse() as result:
                    if result.status in (401, 403):
                        raise SyncError("app_denied" if path.startswith("apps/") else "policy_denied")
                    if result.status != 200:
                        raise SyncError("cloud")
                    data = json.loads(result.read(1024 * 1024))
                    if data["success"] is not True or not isinstance(data["result"], dict):
                        raise SyncError("cloud")
                    return data["result"]
        except (OSError, HTTPException, ValueError, KeyError, TypeError) as exc:
            raise SyncError("cloud") from exc

    def inspect(self, book, rows):
        app = self.api("apps/" + self.app)
        checks = {
            "app": app.get("id") == self.app,
            "aud": app.get("aud") == book.audience,
            "app_time": app.get("session_duration") in ("72h", "72h0m0s", "259200s"),
            "attached": [p.get("id") for p in app.get("policies", [])] == [self.policy],
        }
        policy = self.api("policies/" + self.policy)
        checks.update({
            "id": policy.get("id") == self.policy,
            "single": policy.get("app_count") == 1,
            "allow": policy.get("decision") == "allow" and policy.get("name"),
            "time": policy.get("session_duration") in ("72h", "72h0m0s", "259200s"),
        })
        for key in ("exclude", "require", "approval_required", "isolation_required",
                    "purpose_justification_required", "approval_groups"):
            checks[key] = not policy.get(key)
        checks["connection_rules"] = isinstance(policy.get("connection_rules", {}), dict)
        failed = [name for name, passed in checks.items() if not passed]
        if failed:
            raise SyncError("conflict", ", ".join(failed))
        members = set()
        for rule in policy["include"]:
            require(set(rule) == {"email"} and set(rule["email"]) == {"email"})
            members.add(address(rule["email"]["email"]))
        require(len(members) == len(policy["include"]) and book.owner in members
                and members <= set(rows) | {book.owner})
        return policy, members

    def sync(self, book, *, check_only=False):
        try:
            with book.edit() as rows:
                policy, current = self.inspect(book, rows)
                desired = {book.owner} | {email for email, item in rows.items() if item["state"] != "removing"}
                # Never silently restore a guest removed by an administrator.
                missing = [k for k in rows if rows[k]["state"] == "active" and k not in current]
                if missing:
                    for email in missing:
                        rows[email]["state"] = "removing"
                    book.write(rows)
                    raise SyncError("conflict")
                if check_only:
                    return
                if current != desired:
                    payload = {k: policy[k] for k in (
                        "name", "decision", "require", "exclude", "session_duration", "mfa_config", "connection_rules",
                        "approval_required", "isolation_required", "purpose_justification_required",
                        "purpose_justification_prompt"
                    ) if policy.get(k) is not None}
                    payload["include"] = [{"email": {"email": email}} for email in sorted(desired)]
                    self.api("policies/" + self.policy, payload)
                    after, confirmed = self.inspect(book, rows)
                    require(confirmed == desired and all(after.get(k) == policy.get(k) for k in payload if k != "include"))
                book.write({k: dict(v, state="active") for k, v in rows.items() if k in desired})
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            raise SyncError("conflict") from exc
