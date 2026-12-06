"""The helper that adds new development users to a running Keycloak (no server needed)."""

import json

from scripts.keycloak_add_clients import REALM_FILE
from scripts.keycloak_add_users import missing_users, user_body

REALM = json.loads(REALM_FILE.read_text(encoding="utf-8"))


def test_the_second_manager_is_in_the_realm_file_with_the_manager_role() -> None:
    users = {u["username"]: u for u in REALM["users"]}
    assert users["alpha.manager2"]["realmRoles"] == ["sales_manager"]
    assert users["alpha.manager2"]["id"] != users["alpha.manager"]["id"]
    assert users["alpha.manager2"]["email"] != users["alpha.manager"]["email"]


def test_only_users_keycloak_lacks_are_listed() -> None:
    everyone = {u["username"] for u in REALM["users"]}
    assert missing_users(REALM, everyone) == []
    todo = missing_users(REALM, everyone - {"alpha.manager2"})
    assert [u["username"] for u in todo] == ["alpha.manager2"]


def test_the_body_carries_the_real_password_not_the_placeholder() -> None:
    user = next(u for u in REALM["users"] if u["username"] == "alpha.manager2")
    assert "${" in json.dumps(user)  # the file never holds a password
    body = user_body(user, "example-only-password")
    assert body["credentials"] == [
        {"type": "password", "value": "example-only-password", "temporary": False}
    ]
    assert "realmRoles" not in body
    assert "${" not in json.dumps(body)
    assert body["username"] == "alpha.manager2"
