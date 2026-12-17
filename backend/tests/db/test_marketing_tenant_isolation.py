# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""One organisation can never see or change another organisation's marketing data (MKT-308).

Beta builds a campaign, a segment, a contact and a lead; alpha's manager then tries every route
with those ids. The answer must be 404 - the same as for an id that never existed, so alpha cannot
even learn that the record exists - and nothing of beta's may appear in alpha's lists or reports.
And the other way round."""

import uuid
from typing import Any

import pytest

from tests.db.test_marketing_api import URL, made
from tests.db.test_marketing_members import contact, lead
from tests.db.test_quotes_api import api, auth, code_of, ok, world

SEGMENTS = "/api/v1/marketing/segments"
REPORT = "/api/v1/marketing/report"


def segment(api: Any, auth: Any, who: str) -> dict[str, Any]:
    body = {"name": f"Aud {uuid.uuid4().hex[:8]}", "conditions": {}}
    created: dict[str, Any] = ok(api.post(SEGMENTS, json=body, headers=auth(who)), 201)
    return created


def waiting(api: Any, auth: Any, who: str) -> dict[str, Any]:
    """A campaign of ``who``'s organisation that is waiting for an approval."""
    item = made(api, auth, who, name=f"Secret {uuid.uuid4().hex[:8]}")
    audience = segment(api, auth, who)
    changed = ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={
                "version": item["version"],
                "start_date": "2026-12-30",
                "segment_id": audience["id"],
                "template_id": ok(
                    api.post(
                        "/api/v1/communications/templates",
                        json={
                            "name": f"Offer {uuid.uuid4().hex[:8]}",
                            "subject": "Hi",
                            "body": "Hello.",
                        },
                        headers=auth(who),
                    ),
                    201,
                )["id"],
            },
            headers=auth(who),
        )
    )
    sent: dict[str, Any] = ok(
        api.post(
            f"{URL}/{item['id']}/submit", json={"version": changed["version"]}, headers=auth(who)
        )
    )
    return sent


@pytest.fixture
def beta(api: Any, auth: Any) -> dict[str, Any]:
    return {
        "campaign": made(api, auth, "beta.admin", name=f"Beta only {uuid.uuid4().hex[:8]}"),
        "segment": segment(api, auth, "beta.admin"),
        "contact": contact(api, auth, "beta.admin"),
        "lead": lead(api, auth, "beta.admin"),
    }


def test_alpha_cannot_reach_a_beta_campaign_by_id(
    api: Any, auth: Any, beta: dict[str, Any]
) -> None:
    cid, version = beta["campaign"]["id"], beta["campaign"]["version"]
    me = auth("alpha.manager")
    reads = ["", "/message-preview", "/consent-check", "/report", "/members"]
    for suffix in reads:
        assert api.get(f"{URL}/{cid}{suffix}", headers=me).status_code == 404, suffix
    assert (
        api.patch(
            f"{URL}/{cid}", json={"version": version, "name": "Mine now"}, headers=me
        ).status_code
        == 404
    )
    for action, body in (
        ("status", {"version": version, "status": "archived"}),
        ("submit", {"version": version}),
        ("members", {"contact_ids": [str(uuid.uuid4())]}),
    ):
        assert api.post(f"{URL}/{cid}/{action}", json=body, headers=me).status_code == 404, action
    again = ok(api.get(f"{URL}/{cid}", headers=auth("beta.admin")))
    assert again["name"] == beta["campaign"]["name"] and again["version"] == version


def test_a_waiting_beta_campaign_cannot_be_decided_by_an_alpha_manager(api: Any, auth: Any) -> None:
    item = waiting(api, auth, "beta.admin")
    body = {"version": item["version"], "note": "no"}
    for action in ("approve", "reject"):
        response = api.post(
            f"{URL}/{item['id']}/{action}", json=body, headers=auth("alpha.manager2")
        )
        assert response.status_code == 404, action
    still = ok(api.get(f"{URL}/{item['id']}", headers=auth("beta.admin")))
    assert still["status"] == "pending_approval"


def test_alpha_cannot_reach_a_beta_segment_by_id(api: Any, auth: Any, beta: dict[str, Any]) -> None:
    sid, version = beta["segment"]["id"], beta["segment"]["version"]
    me = auth("alpha.manager")
    assert api.get(f"{SEGMENTS}/{sid}", headers=me).status_code == 404
    assert api.get(f"{SEGMENTS}/{sid}/people", headers=me).status_code == 404
    patch = api.patch(f"{SEGMENTS}/{sid}", json={"version": version, "name": "Taken"}, headers=me)
    assert patch.status_code == 404
    assert (
        api.post(f"{SEGMENTS}/{sid}/archive", json={"version": version}, headers=me).status_code
        == 404
    )
    assert ok(api.get(f"{SEGMENTS}/{sid}", headers=auth("beta.admin")))["archived_at"] is None


def test_a_campaign_cannot_use_another_organisations_segment(
    api: Any, auth: Any, beta: dict[str, Any]
) -> None:
    mine = made(api, auth, "alpha.manager")
    response = api.patch(
        f"{URL}/{mine['id']}",
        json={"version": mine["version"], "segment_id": beta["segment"]["id"]},
        headers=auth("alpha.manager"),
    )
    assert response.status_code in (404, 422)
    assert ok(api.get(f"{URL}/{mine['id']}", headers=auth("alpha.manager")))["segment_id"] is None
    created = api.post(
        URL,
        json={"name": "Sneaky", "channel": "email", "segment_id": beta["segment"]["id"]},
        headers=auth("alpha.manager"),
    )
    assert created.status_code in (404, 422)


def test_a_member_must_belong_to_the_campaigns_own_organisation(
    api: Any, auth: Any, beta: dict[str, Any]
) -> None:
    mine = made(api, auth, "alpha.manager")
    for body in ({"contact_ids": [beta["contact"]]}, {"lead_ids": [beta["lead"]]}):
        response = api.post(f"{URL}/{mine['id']}/members", json=body, headers=auth("alpha.manager"))
        assert code_of(response) == (404, "recipient_not_found")
    page = ok(api.get(f"{URL}/{mine['id']}/members", headers=auth("alpha.manager")))
    assert page["total"] == 0


def test_a_beta_member_id_does_not_open_under_an_alpha_campaign(
    api: Any, auth: Any, beta: dict[str, Any]
) -> None:
    theirs = beta["campaign"]
    ok(
        api.post(
            f"{URL}/{theirs['id']}/members",
            json={"contact_ids": [beta["contact"]]},
            headers=auth("beta.admin"),
        )
    )
    member = ok(api.get(f"{URL}/{theirs['id']}/members", headers=auth("beta.admin")))["items"][0]
    mine = made(api, auth, "alpha.manager")
    for path in (f"/{member['id']}", f"/{member['id']}/remove"):
        url = f"{URL}/{mine['id']}/members{path}"
        response = (api.get if path.count("/") == 1 else api.post)(
            url, headers=auth("alpha.manager")
        )
        assert response.status_code == 404, path


def test_nothing_of_beta_shows_in_alpha_lists_or_reports(
    api: Any, auth: Any, beta: dict[str, Any]
) -> None:
    me = auth("alpha.manager")
    names = {
        "campaigns": [r["name"] for r in ok(api.get(f"{URL}?limit=100", headers=me))["items"]],
        "segments": [r["name"] for r in ok(api.get(f"{SEGMENTS}?limit=100", headers=me))["items"]],
        "report": [r["name"] for r in ok(api.get(f"{REPORT}?limit=100", headers=me))["items"]],
    }
    assert beta["campaign"]["name"] not in names["campaigns"] + names["report"]
    assert beta["segment"]["name"] not in names["segments"]


def test_the_dashboard_counts_only_the_callers_own_organisation(api: Any, auth: Any) -> None:
    before = ok(api.get("/api/v1/marketing/summary", headers=auth("alpha.manager")))
    for n in range(3):
        made(api, auth, "beta.admin", name=f"Count {n} {uuid.uuid4().hex[:6]}")
    after = ok(api.get("/api/v1/marketing/summary", headers=auth("alpha.manager")))
    assert after == before


def test_alpha_work_is_just_as_hidden_from_beta(api: Any, auth: Any) -> None:
    item = made(api, auth, "alpha.manager")
    audience = segment(api, auth, "alpha.manager")
    other = auth("beta.admin")
    assert api.get(f"{URL}/{item['id']}", headers=other).status_code == 404
    assert api.get(f"{URL}/{item['id']}/report", headers=other).status_code == 404
    assert api.get(f"{SEGMENTS}/{audience['id']}/people", headers=other).status_code == 404
