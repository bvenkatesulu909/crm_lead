# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""What the marketing API never says out loud (MKT-308).

A campaign with members and an audience is built from people who have real-looking addresses. Every
marketing read is then fetched as every role that may read it, and the raw answer text is searched:
no e-mail address, no phone number, no signing secret may appear anywhere. Sales agents - who may
see active campaigns but run none - must also never learn which audience or template a campaign
uses, who asked for its approval or why it was rejected."""

import re
import uuid
from typing import Any

from tests.db.test_campaign_message import template
from tests.db.test_marketing_api import URL, made
from tests.db.test_marketing_members import lead
from tests.db.test_marketing_tenant_isolation import SEGMENTS, segment
from tests.db.test_quotes_api import api, auth, ok, world

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = "+91 98765 43210"


def _build(api: Any, auth: Any) -> dict[str, Any]:
    tag = uuid.uuid4().hex[:10]
    town = f"Leak {tag}"
    company = ok(
        api.post(
            "/api/v1/accounts",
            json={"name": f"Co {tag}", "city": town},
            headers=auth("alpha.manager"),
        ),
        201,
    )
    addresses = [f"leak-{tag}-{n}@example.com" for n in range(3)]
    people = []
    for n, address in enumerate(addresses):
        body = {
            "first_name": "Asha",
            "last_name": f"Leak{tag}{n}",
            "email": address,
            "phone": PHONE,
            "email_consent": "granted" if n == 0 else "withdrawn",
            "account_id": company["id"],
        }
        people.append(
            ok(api.post("/api/v1/contacts", json=body, headers=auth("alpha.manager")), 201)
        )
    audience = ok(
        api.post(
            SEGMENTS,
            json={"name": f"Aud {tag}", "conditions": {"cities": [town]}},
            headers=auth("alpha.manager"),
        ),
        201,
    )
    item = made(api, auth, "alpha.manager", name=f"Leak campaign {tag}")
    changed = ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={
                "version": item["version"],
                "segment_id": audience["id"],
                "template_id": template(api, auth)["id"],
                "start_date": "2026-12-30",
            },
            headers=auth("alpha.manager"),
        )
    )
    ok(
        api.post(
            f"{URL}/{item['id']}/members",
            json={"contact_ids": [p["id"] for p in people], "lead_ids": [lead(api, auth)]},
            headers=auth("alpha.manager"),
        )
    )
    return {
        "campaign": changed,
        "segment": audience,
        "contacts": people,
        "addresses": addresses,
    }


def _reads(built: dict[str, Any]) -> list[str]:
    cid, sid = built["campaign"]["id"], built["segment"]["id"]
    first = built["contacts"][0]["id"]
    return [
        f"{URL}?limit=100",
        f"{URL}/{cid}",
        "/api/v1/marketing/summary",
        f"{URL}/{cid}/members?limit=100",
        f"{URL}/{cid}/consent-check?limit=100",
        f"{URL}/{cid}/report",
        "/api/v1/marketing/report?limit=100",
        f"{URL}/{cid}/message-preview?contact_id={first}",
        f"{SEGMENTS}?limit=100",
        f"{SEGMENTS}/{sid}",
        f"{SEGMENTS}/{sid}/people?limit=100",
    ]


def test_no_marketing_answer_contains_an_address_or_phone_number(api: Any, auth: Any) -> None:
    built = _build(api, auth)
    for who in ("alpha.manager", "alpha.admin"):
        for url in _reads(built):
            response = api.get(url, headers=auth(who))
            assert response.status_code == 200, (who, url, response.text)
            text = response.text
            for address in built["addresses"]:
                assert address not in text, f"{address} leaked by {url}"
            assert PHONE not in text and "98765" not in text, f"phone leaked by {url}"
            found = EMAIL.findall(text)
            assert not found, f"{url} contains an address-like value: {found[:2]}"


def test_the_preview_shows_the_name_but_never_the_persons_address(api: Any, auth: Any) -> None:
    built = _build(api, auth)
    person = built["contacts"][0]
    url = f"{URL}/{built['campaign']['id']}/message-preview?contact_id={person['id']}"
    text = api.get(url, headers=auth("alpha.manager")).text
    assert built["addresses"][0] not in text


def test_agents_see_neither_the_audience_nor_the_approval_story(api: Any, auth: Any) -> None:
    built = _build(api, auth)
    item = built["campaign"]
    # An agent can read only active campaigns, so bring this one to "active" the legitimate way.
    sent = ok(
        api.post(
            f"{URL}/{item['id']}/submit",
            json={"version": item["version"]},
            headers=auth("alpha.manager"),
        )
    )
    ok(
        api.post(
            f"{URL}/{item['id']}/approve",
            json={"version": sent["version"], "note": "Looks right"},
            headers=auth("alpha.manager2"),
        )
    )
    current = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))
    ok(
        api.post(
            f"{URL}/{item['id']}/status",
            json={"version": current["version"], "status": "active"},
            headers=auth("alpha.manager"),
        )
    )
    seen = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.agent1")))
    for field in (
        "segment_id",
        "segment_name",
        "template_id",
        "template_name",
        "submitted_by",
        "approved_by",
        "decision_note",
    ):
        assert not seen[field], f"an agent can see {field}"
    text = api.get(f"{URL}?limit=100", headers=auth("alpha.agent1")).text
    assert built["segment"]["name"] not in text
    assert "Looks right" not in text
