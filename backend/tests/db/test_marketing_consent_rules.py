# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""Consent, end to end through the marketing API (MKT-308). Missing consent is never a yes.

``test_campaign_consent_check.py`` proves that the consent check, the segment counts and the
pre-send gate agree case by case. This file proves the rules a person would notice: an answer
that changes after someone joined a campaign changes who can be e-mailed, silence is not
permission however the person got into the campaign, and the figures always add up."""

import uuid
from typing import Any

from tests.db.test_marketing_api import URL, made
from tests.db.test_quotes_api import api, auth, ok, world

SEGMENTS = "/api/v1/marketing/segments"


def _contact(api: Any, auth: Any, **fields: Any) -> str:
    body = {
        "first_name": "Asha",
        "last_name": f"C{uuid.uuid4().hex[:8]}",
        "email": f"{uuid.uuid4().hex}@example.com",
        **fields,
    }
    return str(
        ok(api.post("/api/v1/contacts", json=body, headers=auth("alpha.manager")), 201)["id"]
    )


def _check(api: Any, auth: Any, campaign: dict[str, Any]) -> dict[str, Any]:
    url = f"{URL}/{campaign['id']}/consent-check?limit=100"
    body: dict[str, Any] = ok(api.get(url, headers=auth("alpha.manager")))
    return body


def _campaign_with(api: Any, auth: Any, *people: str) -> dict[str, Any]:
    item = made(api, auth, "alpha.manager")
    ok(
        api.post(
            f"{URL}/{item['id']}/members",
            json={"contact_ids": list(people)},
            headers=auth("alpha.manager"),
        )
    )
    return item


def _answer(api: Any, auth: Any, contact_id: str, value: str) -> None:
    url = f"/api/v1/contacts/{contact_id}"
    version = ok(api.get(url, headers=auth("alpha.manager")))["version"]
    body = {"version": version, "email_consent": value}
    ok(api.patch(url, json=body, headers=auth("alpha.manager")))


def _row(report: dict[str, Any], contact_id: str) -> dict[str, Any]:
    [row] = [r for r in report["items"] if r["contact_id"] == contact_id]
    found: dict[str, Any] = row
    return found


def test_silence_is_never_permission(api: Any, auth: Any) -> None:
    """No answer, a withdrawn answer and no address leave someone out, even when added by hand."""
    silent = _contact(api, auth)
    withdrawn = _contact(api, auth, email_consent="withdrawn")
    no_address = _contact(api, auth, email=None, email_consent="granted")
    item = _campaign_with(api, auth, silent, withdrawn, no_address)
    report = _check(api, auth, item)
    assert report["reachable"] == 0
    assert _row(report, silent)["reason"] == "consent_unknown"
    assert _row(report, withdrawn)["reason"] == "consent_withdrawn"
    assert _row(report, no_address)["reason"] == "no_email"


def test_changing_an_answer_changes_who_can_be_e_mailed(api: Any, auth: Any) -> None:
    person = _contact(api, auth, email_consent="granted")
    item = _campaign_with(api, auth, person)
    assert _row(_check(api, auth, item), person)["reachable"] is True
    _answer(api, auth, person, "withdrawn")
    after = _check(api, auth, item)
    assert _row(after, person)["reason"] == "consent_withdrawn" and after["reachable"] == 0
    _answer(api, auth, person, "granted")
    assert _row(_check(api, auth, item), person)["reachable"] is True


def test_a_withdrawn_person_stays_out_when_the_audience_also_finds_them(
    api: Any, auth: Any
) -> None:
    """Being picked twice (by hand and by a segment) cannot add up to a yes."""
    town = f"Twice {uuid.uuid4().hex[:6]}"
    company = ok(
        api.post(
            "/api/v1/accounts",
            json={"name": f"Co {uuid.uuid4().hex[:8]}", "city": town},
            headers=auth("alpha.manager"),
        ),
        201,
    )
    person = _contact(api, auth, email_consent="withdrawn", account_id=company["id"])
    audience = ok(
        api.post(
            SEGMENTS,
            json={"name": f"Aud {uuid.uuid4().hex[:8]}", "conditions": {"cities": [town]}},
            headers=auth("alpha.manager"),
        ),
        201,
    )
    item = _campaign_with(api, auth, person)
    ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={"version": item["version"], "segment_id": audience["id"]},
            headers=auth("alpha.manager"),
        )
    )
    report = _check(api, auth, item)
    assert report["total"] == 1, "one person, counted once"
    assert (report["reachable"], _row(report, person)["reason"]) == (0, "consent_withdrawn")


def test_the_figures_add_up(api: Any, auth: Any) -> None:
    people = [
        _contact(api, auth, email_consent="granted"),
        _contact(api, auth, email_consent="granted"),
        _contact(api, auth),
        _contact(api, auth, email_consent="withdrawn"),
        _contact(api, auth, email=None),
    ]
    item = _campaign_with(api, auth, *people)
    report = _check(api, auth, item)
    assert report["total"] == len(people) == len(report["items"])
    assert report["reachable"] == sum(1 for r in report["items"] if r["reachable"]) == 2
    assert report["reachable"] + sum(report["reasons"].values()) == report["total"]
    assert all(r["reason"] is None for r in report["items"] if r["reachable"])
    assert all(r["reason"] for r in report["items"] if not r["reachable"])
    figures = ok(api.get(f"{URL}/{item['id']}/report", headers=auth("alpha.manager")))
    assert figures["members"]["total"] == report["total"]


def test_a_campaign_with_nobody_reaches_nobody(api: Any, auth: Any) -> None:
    item = made(api, auth, "alpha.manager")
    report = _check(api, auth, item)
    assert (report["total"], report["reachable"], report["items"]) == (0, 0, [])
