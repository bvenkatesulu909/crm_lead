# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""Audience filters on the contact's company, and the paged list of who matches (MKT-304)."""

import uuid
from typing import Any

import pytest

from tests.db.test_quotes_api import api, auth, code_of, ok, world

SEGMENTS = "/api/v1/marketing/segments"


def account(api: Any, auth: Any, who: str = "alpha.manager", **fields: Any) -> str:
    body = {"name": f"Co {uuid.uuid4().hex[:8]}", **fields}
    created: dict[str, Any] = ok(api.post("/api/v1/accounts", json=body, headers=auth(who)), 201)
    return str(created["id"])


def contact(api: Any, auth: Any, who: str = "alpha.manager", **fields: Any) -> str:
    body = {"first_name": "Asha", "last_name": f"P{uuid.uuid4().hex[:8]}", **fields}
    created: dict[str, Any] = ok(api.post("/api/v1/contacts", json=body, headers=auth(who)), 201)
    return str(created["id"])


def segment(api: Any, auth: Any, conditions: dict[str, Any]) -> dict[str, Any]:
    body = {"name": f"S {uuid.uuid4().hex[:8]}", "conditions": conditions}
    created: dict[str, Any] = ok(api.post(SEGMENTS, json=body, headers=auth("alpha.manager")), 201)
    return created


def people(api: Any, auth: Any, item: dict[str, Any], query: str = "") -> dict[str, Any]:
    url = f"{SEGMENTS}/{item['id']}/people{query}"
    body: dict[str, Any] = ok(api.get(url, headers=auth("alpha.manager")))
    return body


def ids(page: dict[str, Any]) -> set[str]:
    return {row["contact_id"] for row in page["items"]}


@pytest.fixture
def two_companies(api: Any, auth: Any) -> tuple[str, str]:
    """A contact in Vijayawada (IT, enterprise) and one in Berlin (retail, small business)."""
    town = f"Vijayawada {uuid.uuid4().hex[:6]}"
    first = account(
        api,
        auth,
        country="IN",
        region="Andhra Pradesh",
        city=town,
        industry="Software",
        segment="enterprise",
    )
    second = account(
        api, auth, country="DE", city="Berlin", industry="Retail", segment="small_business"
    )
    return contact(api, auth, account_id=first), contact(api, auth, account_id=second)


@pytest.mark.parametrize(
    "conditions",
    [
        {"countries": ["IN"]},
        {"regions": ["andhra pradesh"]},
        {"industries": ["SOFTWARE"]},
        {"account_segments": ["enterprise"]},
        {"countries": ["IN"], "industries": ["software"], "account_segments": ["enterprise"]},
    ],
)
def test_each_company_filter(
    api: Any, auth: Any, two_companies: tuple[str, str], conditions: dict[str, Any]
) -> None:
    india, germany = two_companies
    item = segment(api, auth, conditions)
    found = ids(people(api, auth, item, "?limit=100"))
    assert india in found and germany not in found


def test_city_ignores_capitals_and_combines(
    api: Any, auth: Any, two_companies: tuple[str, str]
) -> None:
    india, _ = two_companies
    one = ok(api.get(f"/api/v1/contacts/{india}", headers=auth("alpha.manager")))
    town = ok(api.get(f"/api/v1/accounts/{one['account_id']}", headers=auth("alpha.manager")))[
        "city"
    ]
    item = segment(api, auth, {"cities": [town.upper()]})
    assert ids(people(api, auth, item)) == {india}
    assert item["audience"]["matching"] == 1
    assert any(town.lower() in line for line in item["summary"])
    nothing = segment(api, auth, {"cities": [town], "countries": ["DE"]})
    assert people(api, auth, nothing)["total"] == 0


def test_the_list_agrees_with_the_counts_and_says_why(api: Any, auth: Any) -> None:
    company = account(api, auth, city=f"Town {uuid.uuid4().hex[:6]}")
    yes = contact(api, auth, account_id=company, email=f"{uuid.uuid4().hex}@example.com")
    # Set afterwards, so this file does not depend on the separate contact-creation fix.
    url = f"/api/v1/contacts/{yes}"
    version = ok(api.get(url, headers=auth("alpha.manager")))["version"]
    body = {"version": version, "email_consent": "granted"}
    ok(api.patch(url, json=body, headers=auth("alpha.manager")))
    unknown = contact(api, auth, account_id=company, email=f"{uuid.uuid4().hex}@example.com")
    nomail = contact(api, auth, account_id=company)
    town = ok(api.get(f"/api/v1/accounts/{company}", headers=auth("alpha.manager")))["city"]
    item = segment(api, auth, {"cities": [town]})
    page = people(api, auth, item)
    by_id = {r["contact_id"]: r for r in page["items"]}
    assert (by_id[yes]["reachable"], by_id[yes]["reason"]) == (True, None)
    assert by_id[unknown]["reason"] == "consent_unknown"
    assert by_id[nomail]["reason"] == "no_email"
    assert all("email" not in r for r in page["items"])
    assert page["total"] == item["audience"]["matching"] == 3
    assert item["audience"]["reachable"] == 1
    first, rest = people(api, auth, item, "?limit=2"), people(api, auth, item, "?limit=2&offset=2")
    assert (len(first["items"]), len(rest["items"])) == (2, 1)
    assert not ids(first) & ids(rest)


@pytest.mark.parametrize(
    "conditions",
    [
        {"countries": ["India"]},
        {"countries": "IN"},
        {"cities": [""]},
        {"cities": ["x" * 101]},
        {"cities": [f"c{n}" for n in range(11)]},
        {"account_segments": ["gold"]},
        {"industries": [5]},
        {"has_account": False, "countries": ["IN"]},
    ],
)
def test_bad_conditions_are_refused(api: Any, auth: Any, conditions: dict[str, Any]) -> None:
    response = api.post(
        f"{SEGMENTS}/preview", json={"conditions": conditions}, headers=auth("alpha.manager")
    )
    assert code_of(response) == (422, "invalid_segment")


def test_who_may_see_the_people(api: Any, auth: Any) -> None:
    item = segment(api, auth, {})
    url = f"{SEGMENTS}/{item['id']}/people"
    for who in ("alpha.agent1", "alpha.support", "alpha.customer"):
        assert api.get(url, headers=auth(who)).status_code == 403
    assert api.get(url).status_code == 401
    assert api.get(url, headers=auth("beta.admin")).status_code == 404
    missing = f"{SEGMENTS}/{uuid.uuid4()}/people"
    assert api.get(missing, headers=auth("alpha.manager")).status_code == 404
    for bad in ("?limit=101", "?limit=0", "?offset=-1"):
        assert api.get(url + bad, headers=auth("alpha.manager")).status_code == 422


def test_another_organisations_contacts_never_appear(api: Any, auth: Any) -> None:
    town = f"Shared {uuid.uuid4().hex[:6]}"
    theirs = account(api, auth, "beta.admin", city=town)
    contact(api, auth, "beta.admin", account_id=theirs)
    item = segment(api, auth, {"cities": [town]})
    assert people(api, auth, item)["total"] == 0
    assert item["audience"]["matching"] == 0
