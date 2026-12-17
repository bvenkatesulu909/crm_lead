# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""Who may call which marketing endpoint (MKT-308).

One table lists every ``/api/v1/marketing`` operation and the lowest group that may call it.
The test then calls each operation as every kind of user: people below the group get 403, nobody
signed in gets 401, people in the group get anything but 401/403 (a made-up id is a 404, an empty
body a 422 - what matters is that the door was open). A second test fails when a marketing route
exists that is not in the table, so a new endpoint cannot ship without a decision on who may use it.
"""

import uuid
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from scripts.export_openapi import build_openapi
from tests.db.test_quotes_api import api, auth, world

BASE = "/api/v1/marketing"
SOMEONE = "00000000-0000-4000-8000-000000000001"

# Groups, lowest to highest. A user in a group may also do everything of the groups listed for it.
# beta.admin is a tenant administrator of ANOTHER organisation: the same role may open the same
# doors; what it may see behind them is the tenant isolation tests' business.
READ = {"alpha.admin", "beta.admin", "alpha.manager", "alpha.manager2", "alpha.agent1"}
WRITE = {"alpha.admin", "beta.admin", "alpha.manager", "alpha.manager2"}
APPROVE = {"alpha.manager", "alpha.manager2"}  # sales managers only, tenant admins decide nothing
ADMIN = {"alpha.admin", "beta.admin"}
EVERYONE = {
    "alpha.admin",
    "alpha.manager",
    "alpha.manager2",
    "alpha.agent1",
    "alpha.support",
    "alpha.customer",
    "beta.admin",
}

# (method, path template, who may call it)
TABLE: list[tuple[str, str, set[str]]] = [
    ("GET", "/summary", READ),
    ("GET", "/campaigns", READ),
    ("GET", "/campaigns/{id}", READ),
    ("POST", "/campaigns", WRITE),
    ("PATCH", "/campaigns/{id}", WRITE),
    ("POST", "/campaigns/{id}/status", WRITE),
    ("POST", "/campaigns/{id}/submit", WRITE),
    ("POST", "/campaigns/{id}/approve", APPROVE),
    ("POST", "/campaigns/{id}/reject", APPROVE),
    ("GET", "/campaigns/{id}/message-preview", WRITE),
    ("GET", "/campaigns/{id}/consent-check", WRITE),
    ("GET", "/campaigns/{id}/report", WRITE),
    ("GET", "/report", WRITE),
    ("GET", "/campaigns/{id}/members", WRITE),
    ("POST", "/campaigns/{id}/members", WRITE),
    ("GET", "/campaigns/{id}/members/{member}", WRITE),
    ("POST", "/campaigns/{id}/members/{member}/remove", WRITE),
    ("GET", "/segments", WRITE),
    ("POST", "/segments", WRITE),
    ("POST", "/segments/preview", WRITE),
    ("GET", "/segments/{id}", WRITE),
    ("PATCH", "/segments/{id}", WRITE),
    ("POST", "/segments/{id}/archive", WRITE),
    ("GET", "/segments/{id}/people", WRITE),
    ("GET", "/settings", WRITE),
    ("PUT", "/settings", ADMIN),
    ("GET", "/suppressions", ADMIN),
    ("POST", "/suppressions/check", ADMIN),
    ("POST", "/suppressions/{id}/lift", ADMIN),
]


def _url(template: str) -> str:
    return BASE + template.replace("{id}", SOMEONE).replace("{member}", SOMEONE)


def _call(api: Any, method: str, url: str, headers: dict[str, str] | None) -> int:
    body: dict[str, Any] | None = {} if method in ("POST", "PATCH") else None
    return int(api.request(method, url, json=body, headers=headers or {}).status_code)


def _marketing_operations() -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for path, item in build_openapi()["paths"].items():
        if path.startswith(BASE):
            short = path[len(BASE) :]
            found |= {(m.upper(), short) for m in item}
    return found


def _normal(template: str) -> str:
    """The contract names path parameters (campaign_id...); the table names them {id}/{member}."""
    parts = []
    for part in template.split("/"):
        if part.startswith("{") and "member" in part:
            parts.append("{member}")
        elif part.startswith("{"):
            parts.append("{id}")
        else:
            parts.append(part)
    return "/".join(parts)


def test_every_marketing_route_is_in_the_table() -> None:
    live = {(m, _normal(p)) for m, p in _marketing_operations()}
    listed = {(m, p) for m, p, _ in TABLE}
    assert live - listed == set(), "a marketing route has no decision about who may call it"
    assert listed - live == set(), "the table lists a route that no longer exists"


@pytest.mark.parametrize(("method", "template", "allowed"), TABLE)
def test_who_may_call_what(
    api: Any, auth: Any, method: str, template: str, allowed: set[str]
) -> None:
    url = _url(template)
    for who in sorted(EVERYONE):
        status = _call(api, method, url, auth(who))
        if who in allowed:
            assert status not in (401, 403), f"{who} should reach {method} {template}, got {status}"
        else:
            assert status == 403, f"{who} must be refused {method} {template}, got {status}"
    assert _call(api, method, url, None) == 401, f"{method} {template} must need a sign-in"


def test_a_token_for_another_audience_is_not_a_marketing_token(api: Any) -> None:
    """A made-up bearer value is no better than no token."""
    status = _call(api, "GET", f"{BASE}/campaigns", {"Authorization": "Bearer not-a-token"})
    assert status == 401


def test_the_public_unsubscribe_page_needs_no_sign_in_but_never_trusts_the_link(api: Any) -> None:
    app = cast(FastAPI, cast(TestClient, api).app)
    app.state.settings = app.state.settings.model_copy(
        update={"unsubscribe_secret": SecretStr("u" * 48)}
    )
    for method in ("GET", "POST"):
        status = _call(api, method, f"/api/v1/public/unsubscribe/{uuid.uuid4().hex}", None)
        assert status not in (401, 403, 500)
        assert status in (400, 404, 410, 422)
