# ruff: noqa: F811 - pytest fixtures imported from other test files are used as parameters
"""The suppression list screen's API (ADR 0043, MK1b): list, check an address, lift.

Entries are made the way production makes them: by the public unsubscribe link, through the API.
"""

import uuid
from typing import Any

from sqlalchemy import select

from app.modules.communications import unsubscribe_rules
from app.modules.communications.models import EmailSuppression
from tests.db.test_communications_send import leads, set_contact  # noqa: F401
from tests.db.test_quotes_api import api, auth, ok, world  # noqa: F401
from tests.db.test_unsubscribe import UNSUB, _token, linked  # noqa: F401

BASE = "/api/v1/marketing/suppressions"


def _make_entry(linked: Any, world: Any, leads: Any, lead: str = "L1") -> None:
    assert linked.post(f"{UNSUB}/{_token(world, lead_id=leads[lead])}").status_code == 200


def test_an_administrator_sees_the_list_without_addresses(linked, auth, world, leads) -> None:
    _make_entry(linked, world, leads)
    page = ok(linked.get(BASE, headers=auth("alpha.admin")))
    assert page["total"] == 1
    [item] = page["items"]
    assert item["reason"] == "unsubscribed" and item["source"] == "unsubscribe_link"
    digest = unsubscribe_rules.address_hash("l1@example.test")
    assert item["hash_prefix"] == digest[:8]
    assert "l1@example.test" not in str(page) and digest not in str(page)
    assert set(item) == {
        "id",
        "reason",
        "source",
        "hash_prefix",
        "created_at",
        "lifted_at",
        "lift_note",
    }


def test_only_administrators_may_use_it(linked, auth, world, leads) -> None:
    _make_entry(linked, world, leads)
    entry = ok(linked.get(BASE, headers=auth("alpha.admin")))["items"][0]["id"]
    for who in ("alpha.manager", "alpha.agent1"):
        assert linked.get(BASE, headers=auth(who)).status_code == 403
        assert (
            linked.post(BASE + "/check", json={"address": "a@b.co"}, headers=auth(who)).status_code
            == 403
        )
        assert (
            linked.post(
                f"{BASE}/{entry}/lift", json={"note": "please"}, headers=auth(who)
            ).status_code
            == 403
        )
    assert linked.get(BASE).status_code == 401


def test_another_organisation_sees_nothing_and_cannot_lift(linked, auth, world, leads) -> None:
    _make_entry(linked, world, leads)
    entry = ok(linked.get(BASE, headers=auth("alpha.admin")))["items"][0]["id"]
    assert ok(linked.get(BASE, headers=auth("beta.admin")))["total"] == 0
    response = linked.post(f"{BASE}/{entry}/lift", json={"note": "no"}, headers=auth("beta.admin"))
    assert response.status_code == 404
    mine = ok(linked.get(BASE, headers=auth("alpha.admin")))
    assert mine["total"] == 1 and mine["items"][0]["lifted_at"] is None


def test_checking_an_address_ignores_spelling_and_finds_the_entry(
    linked, auth, world, leads
) -> None:
    _make_entry(linked, world, leads)
    found = ok(
        linked.post(
            BASE + "/check", json={"address": " L1@Example.TEST "}, headers=auth("alpha.admin")
        )
    )
    assert found["suppressed"] is True and found["entry"]["reason"] == "unsubscribed"
    other = ok(
        linked.post(
            BASE + "/check", json={"address": "nobody@example.test"}, headers=auth("alpha.admin")
        )
    )
    assert other == {"suppressed": False, "entry": None}
    # Another organisation does not see it, even for the same address.
    beta = ok(
        linked.post(
            BASE + "/check", json={"address": "l1@example.test"}, headers=auth("beta.admin")
        )
    )
    assert beta["suppressed"] is False


def test_a_text_that_is_not_an_address_is_a_plain_400(linked, auth, world) -> None:
    for text in ("no-at-sign", "a b@c.d"):
        response = linked.post(BASE + "/check", json={"address": text}, headers=auth("alpha.admin"))
        assert response.status_code == 400, response.text
    extra = linked.post(
        BASE + "/check",
        json={"address": "a@b.co", "tenant_id": str(uuid.uuid4())},
        headers=auth("alpha.admin"),
    )
    assert extra.status_code == 422


def test_lifting_moves_the_entry_to_history_and_keeps_the_row(
    linked, auth, world, leads, db_session
) -> None:
    _make_entry(linked, world, leads)
    admin = auth("alpha.admin")
    entry = ok(linked.get(BASE, headers=admin))["items"][0]["id"]
    assert (
        linked.post(
            f"{BASE}/{entry}/lift", json={"note": "  Asked by phone "}, headers=admin
        ).status_code
        == 204
    )
    assert ok(linked.get(BASE, headers=admin))["total"] == 0
    history = ok(linked.get(BASE + "?state=lifted", headers=admin))
    assert history["total"] == 1
    assert history["items"][0]["lift_note"] == "Asked by phone"
    assert ok(linked.get(BASE + "?state=all", headers=admin))["total"] == 1
    assert (
        ok(linked.post(BASE + "/check", json={"address": "l1@example.test"}, headers=admin))[
            "suppressed"
        ]
        is False
    )
    # Lifting again finds nothing active; the row is still in the database.
    again = linked.post(f"{BASE}/{entry}/lift", json={"note": "again"}, headers=admin)
    assert again.status_code == 404
    db_session.rollback()
    assert (
        db_session.scalar(
            select(EmailSuppression.id).where(EmailSuppression.id == uuid.UUID(entry))
        )
        is not None
    )


def test_a_lift_needs_a_short_reason_and_nothing_else(linked, auth, world, leads) -> None:
    _make_entry(linked, world, leads)
    admin = auth("alpha.admin")
    entry = ok(linked.get(BASE, headers=admin))["items"][0]["id"]
    # The shape is checked by the schema (422); a blank reason by the service (400).
    for body, code in (
        ({"note": ""}, 422),
        ({"note": "   "}, 400),
        ({"note": "x" * 201}, 422),
        ({}, 422),
        ({"note": "ok", "lifted_by": "x"}, 422),
    ):
        assert linked.post(f"{BASE}/{entry}/lift", json=body, headers=admin).status_code == code
    assert ok(linked.get(BASE, headers=admin))["total"] == 1
    assert (
        linked.post(f"{BASE}/not-an-id/lift", json={"note": "ok"}, headers=admin).status_code == 422
    )
    assert (
        linked.post(f"{BASE}/{uuid.uuid4()}/lift", json={"note": "ok"}, headers=admin).status_code
        == 404
    )


def test_filters_and_paging_happen_in_the_database(linked, auth, world, leads) -> None:
    _make_entry(linked, world, leads, "L1")
    _make_entry(linked, world, leads, "L2")
    admin = auth("alpha.admin")
    first = ok(linked.get(BASE + "?limit=1", headers=admin))
    second = ok(linked.get(BASE + "?limit=1&offset=1", headers=admin))
    assert first["total"] == second["total"] == 2
    assert first["items"][0]["id"] != second["items"][0]["id"]
    assert ok(linked.get(BASE + "?reason=bounced", headers=admin))["total"] == 0
    assert ok(linked.get(BASE + "?reason=unsubscribed", headers=admin))["total"] == 2
    assert linked.get(BASE + "?state=nonsense", headers=admin).status_code == 400
    assert linked.get(BASE + "?reason=nonsense", headers=admin).status_code == 400
    assert linked.get(BASE + "?limit=1000", headers=admin).status_code == 422
