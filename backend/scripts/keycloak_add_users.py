"""Adds the development users from realm-crm.json that the RUNNING local Keycloak does not have yet.

    python -m scripts.keycloak_add_users            add missing users (e.g. alpha.manager2)
    python -m scripts.keycloak_add_users --dry-run  only list what would be added

Why: Keycloak imports realm-crm.json only on its very first start (see keycloak_add_clients).
This script is the non-destructive way to get a NEW fictional test user into a running Keycloak:
it never changes or deletes an existing user. The password is CRM_DEV_USER_PASSWORD, the same
one every development user shares, read from the environment first, then infrastructure/.env.

After adding a user, run `python -m scripts.seed_dev_data` so the CRM knows the person too.

Needs the Keycloak bootstrap administrator from infrastructure/.env (KEYCLOAK_ADMIN_USER,
KEYCLOAK_ADMIN_PASSWORD). Local development only.
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx

from scripts.keycloak_add_clients import DEFAULT_ENV_FILE, REALM, REALM_FILE, read_env_file


def missing_users(realm: dict[str, Any], existing: set[str]) -> list[dict[str, Any]]:
    """Users in the file that Keycloak lacks (by username)."""
    return [u for u in realm.get("users", []) if u["username"] not in existing]


def user_body(user: dict[str, Any], password: str) -> dict[str, Any]:
    """The Keycloak representation to create: the file's entry with the real password.

    The file holds a ${CRM_DEV_USER_PASSWORD} placeholder, never a password. Roles are assigned
    in a second call, so they are left out here.
    """
    body = {k: v for k, v in user.items() if k not in ("credentials", "realmRoles")}
    body["credentials"] = [{"type": "password", "value": password, "temporary": False}]
    return body


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dry-run", action="store_true", help="only list missing users")
    parser.add_argument("--env-file", type=Path, default=DEFAULT_ENV_FILE)
    parser.add_argument("--url", default=None, help="Keycloak address (default from .env)")
    args = parser.parse_args()

    env = {**read_env_file(args.env_file), **os.environ}
    admin, admin_password = env.get("KEYCLOAK_ADMIN_USER"), env.get("KEYCLOAK_ADMIN_PASSWORD")
    dev_password = env.get("CRM_DEV_USER_PASSWORD")
    if not admin or not admin_password:
        sys.exit(
            f"KEYCLOAK_ADMIN_USER / KEYCLOAK_ADMIN_PASSWORD not set (looked in {args.env_file})"
        )
    if not dev_password and not args.dry_run:
        sys.exit(f"CRM_DEV_USER_PASSWORD not set (looked in {args.env_file})")
    base = args.url or f"http://localhost:{env.get('KEYCLOAK_PORT', '9080')}"

    realm: dict[str, Any] = json.loads(REALM_FILE.read_text(encoding="utf-8"))
    with httpx.Client(base_url=base, timeout=15) as http:
        token = http.post(
            "/realms/master/protocol/openid-connect/token",
            data={
                "grant_type": "password",
                "client_id": "admin-cli",
                "username": admin,
                "password": admin_password,
            },
        )
        if token.status_code != 200:
            sys.exit(f"Keycloak admin login failed (HTTP {token.status_code})")
        http.headers["Authorization"] = f"Bearer {token.json()['access_token']}"

        response = http.get(f"/admin/realms/{REALM}/users", params={"max": 1000})
        response.raise_for_status()
        todo = missing_users(realm, {u["username"] for u in response.json()})
        if not todo:
            print("nothing to add: every user from realm-crm.json already exists")
            return
        for user in todo:
            name, roles = user["username"], user.get("realmRoles", [])
            if args.dry_run:
                print(f"would add {name} (roles: {', '.join(roles) or 'none'})")
                continue
            http.post(
                f"/admin/realms/{REALM}/users", json=user_body(user, dev_password or "")
            ).raise_for_status()
            created = http.get(
                f"/admin/realms/{REALM}/users", params={"username": name, "exact": "true"}
            )
            created.raise_for_status()
            internal_id = created.json()[0]["id"]
            role_reps = []
            for role_name in roles:
                role = http.get(f"/admin/realms/{REALM}/roles/{role_name}")
                role.raise_for_status()
                role_reps.append(role.json())
            if role_reps:
                http.post(
                    f"/admin/realms/{REALM}/users/{internal_id}/role-mappings/realm",
                    json=role_reps,
                ).raise_for_status()
            print(f"added {name} (roles: {', '.join(roles) or 'none'})")


if __name__ == "__main__":
    main()
