# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""Audience segments through the real API (Marketing Sprint 2): save, list, read, change, archive,
preview; the counts and why a contact is not reachable; who may do what; tenant isolation;
made-up and tampered ids; audit entries."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select

from app.core.audit import AuditLog
from app.core.auth.principal import Principal
from app.core.auth.rbac import Role, permissions_for
from app.core.db import bind_tenant
from app.core.errors import ForbiddenError
from app.modules.communications import api as communications_api
from app.modules.contacts.models import Contact
from app.modules.marketing import segment_service
from tests.auth_helpers import TEST_ISSUER
from tests.db.test_quotes_api import api, auth, code_of, ok, world

URL = "/api/v1/marketing/segments"
PREVIEW = f"{URL}/preview"
NOW = datetime.now(UTC)


def seed_contacts(world: Any, db_session: Any) -> None:
    """Six alpha contacts (every consent state, with and without an address) and one beta one. The
    shared world already holds two more alpha contacts, C1 (agent 1) and C2 (agent 2): both have an
    account, no address and an unknown consent."""
    alpha = world.users["alpha.manager"].tenant_id
    beta = world.users["beta.admin"].tenant_id
    a1 = world.ids["A1"]
    agent1, manager = world.users["alpha.agent1"].id, world.users["alpha.manager"].id
    rows: list[dict[str, Any]] = [
        {  # reachable, Hindi, owned by agent1, at an account, primary
            "last_name": "Granted Hindi",
            "email": "a@example.test",
            "email_consent": "granted",
            "email_consent_at": NOW,
            "preferred_language": "hi",
            "owner_id": agent1,
            "account_id": a1,
            "is_primary": True,
        },
        {  # reachable, Telugu, owned by the manager, no account
            "last_name": "Granted Telugu",
            "email": "b@example.test",
            "email_consent": "granted",
            "email_consent_at": NOW,
            "preferred_language": "te",
            "owner_id": manager,
        },
        {"last_name": "Unknown", "email": "c@example.test"},
        {
            "last_name": "Withdrawn",
            "email": "d@example.test",
            "email_consent": "withdrawn",
            "email_consent_at": NOW,
        },
        {  # said yes, but there is no address
            "last_name": "No address",
            "email_consent": "granted",
            "email_consent_at": NOW,
        },
        {"last_name": "Blank address", "email": "   "},  # blank address wins over unknown consent
    ]
    bind_tenant(db_session, alpha)
    added = [Contact(tenant_id=alpha, **row) for row in rows]
    db_session.add_all(added)
    db_session.flush()
    # A yes counts only with an answer in the consent history, as when staff record it.
    for contact in added:
        if contact.email_consent == "granted":
            communications_api.consent_service.record_consent(
                db_session,
                tenant_id=alpha,
                contact_id=contact.id,
                status="granted",
                source="staff",
            )
    db_session.flush()
    bind_tenant(db_session, beta)
    other = Contact(
        tenant_id=beta,
        last_name="Other organisation",
        email="z@example.test",
        email_consent="granted",
        email_consent_at=NOW,
    )
    db_session.add(other)
    db_session.flush()
    communications_api.consent_service.record_consent(
        db_session, tenant_id=beta, contact_id=other.id, status="granted", source="staff"
    )
    db_session.flush()


def create(api: Any, auth: Any, who: str = "alpha.manager", **changes: Any) -> Any:
    return api.post(URL, json={"name": "Hindi speakers"} | changes, headers=auth(who))


def made(api: Any, auth: Any, who: str = "alpha.manager", **changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = ok(create(api, auth, who, **changes), 201)
    return body


# --- happy path ------------------------------------------------------------------------------


def test_create_read_and_list(api, auth, world) -> None:
    item = made(
        api,
        auth,
        description="  People who read Hindi  ",
        conditions={"preferred_languages": ["hi"], "primary_only": True},
    )
    assert item["name"] == "Hindi speakers"
    assert item["description"] == "People who read Hindi"
    assert item["conditions"] == {"preferred_languages": ["hi"], "primary_only": True}
    assert item["summary"][0].startswith("Has an e-mail address")
    assert item["version"] == 1 and item["archived_at"] is None
    assert item["created_by"] == str(world.users["alpha.manager"].id)
    read = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.admin")))
    assert read["id"] == item["id"] and read["audience"] is not None
    page = ok(api.get(URL, headers=auth("alpha.manager")))
    assert [s["id"] for s in page["items"]] == [item["id"]]
    assert (page["total"], page["limit"], page["offset"]) == (1, 25, 0)
    assert page["items"][0]["audience"] is None  # the list never runs a count per row


def test_update_changes_name_conditions_and_clears_the_description(api, auth) -> None:
    item = made(api, auth, description="Old")
    changed = ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={
                "version": 1,
                "name": " Telugu speakers ",
                "clear_description": True,
                "conditions": {"preferred_languages": ["te"]},
            },
            headers=auth("alpha.manager"),
        )
    )
    assert changed["name"] == "Telugu speakers" and changed["description"] is None
    assert changed["conditions"] == {"preferred_languages": ["te"]} and changed["version"] == 2


def test_archive_frees_the_name_and_hides_the_segment_from_the_list(api, auth) -> None:
    item = made(api, auth)
    archived = ok(
        api.post(f"{URL}/{item['id']}/archive", json={"version": 1}, headers=auth("alpha.manager"))
    )
    assert archived["archived_at"] is not None and archived["version"] == 2
    assert ok(api.get(URL, headers=auth("alpha.manager")))["total"] == 0
    with_archived = ok(api.get(f"{URL}?include_archived=true", headers=auth("alpha.manager")))
    assert with_archived["total"] == 1
    made(api, auth)  # the same name can be used again


def test_the_list_can_show_only_the_archived_ones(api, auth) -> None:
    live = made(api, auth, name="Live one")
    old = made(api, auth, name="Old one")
    ok(api.post(f"{URL}/{old['id']}/archive", json={"version": 1}, headers=auth("alpha.manager")))
    only = ok(api.get(f"{URL}?archived_only=true", headers=auth("alpha.manager")))
    assert [i["id"] for i in only["items"]] == [old["id"]]
    assert only["total"] == 1
    # The default is still the live ones, and "include_archived" still means both.
    assert [i["id"] for i in ok(api.get(URL, headers=auth("alpha.manager")))["items"]] == [
        live["id"]
    ]
    both = ok(api.get(f"{URL}?include_archived=true", headers=auth("alpha.manager")))
    assert both["total"] == 2
    # Agents get nothing, whatever they ask for.
    assert api.get(f"{URL}?archived_only=true", headers=auth("alpha.agent1")).status_code == 403
    # Another organisation sees none of them.
    assert ok(api.get(f"{URL}?archived_only=true", headers=auth("beta.admin")))["total"] == 0


# --- the counts ------------------------------------------------------------------------------


def test_counts_explain_who_cannot_be_reached(api, auth, world, db_session) -> None:
    seed_contacts(world, db_session)
    counts = ok(api.post(PREVIEW, json={"conditions": {}}, headers=auth("alpha.manager")))
    # The other organisation's contact is never counted. Reasons are counted once, address first.
    assert counts == {
        "matching": 8,
        "reachable": 2,
        "no_email": 4,
        "consent_unknown": 1,
        "consent_withdrawn": 1,
        "suppressed": 0,
    }
    assert (
        counts["reachable"]
        + counts["no_email"]
        + counts["consent_unknown"]
        + counts["consent_withdrawn"]
        == counts["matching"]
    )


@pytest.mark.parametrize(
    ("conditions", "matching", "reachable"),
    [
        ({"preferred_languages": ["hi"]}, 1, 1),
        ({"preferred_languages": ["hi", "te"]}, 2, 2),
        ({"preferred_languages": ["en"]}, 0, 0),
        ({"primary_only": True}, 1, 1),
        ({"has_account": True}, 3, 1),
        ({"has_account": False}, 5, 1),
    ],
)
def test_each_condition_narrows_the_count(
    api, auth, world, db_session, conditions, matching, reachable
) -> None:
    seed_contacts(world, db_session)
    counts = ok(api.post(PREVIEW, json={"conditions": conditions}, headers=auth("alpha.manager")))
    assert (counts["matching"], counts["reachable"]) == (matching, reachable)


def test_the_owner_condition_counts_only_that_persons_contacts(
    api, auth, world, db_session
) -> None:
    seed_contacts(world, db_session)
    owner = str(world.users["alpha.agent1"].id)
    counts = ok(
        api.post(PREVIEW, json={"conditions": {"owner_id": owner}}, headers=auth("alpha.admin"))
    )
    assert (counts["matching"], counts["reachable"]) == (2, 1)  # one seeded + the world's C1


def test_a_saved_segment_counts_the_same_as_its_preview(api, auth, world, db_session) -> None:
    seed_contacts(world, db_session)
    conditions = {"preferred_languages": ["te"]}
    preview = ok(api.post(PREVIEW, json={"conditions": conditions}, headers=auth("alpha.manager")))
    item = made(api, auth, conditions=conditions)
    assert item["audience"] == preview
    assert ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))["audience"] == preview


def test_counts_follow_the_organisation_of_the_caller(api, auth, world, db_session) -> None:
    seed_contacts(world, db_session)
    beta = ok(api.post(PREVIEW, json={"conditions": {}}, headers=auth("beta.admin")))
    assert (beta["matching"], beta["reachable"]) == (1, 1)


def test_the_counts_hold_numbers_only(api, auth, world, db_session) -> None:
    seed_contacts(world, db_session)
    counts = ok(api.post(PREVIEW, json={"conditions": {}}, headers=auth("alpha.manager")))
    assert set(counts) == {
        "matching",
        "reachable",
        "no_email",
        "consent_unknown",
        "consent_withdrawn",
        "suppressed",
    }
    assert all(isinstance(v, int) for v in counts.values())


# --- validation ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        {"name": ""},
        {"name": "   "},
        {"name": "x" * 121},
        {"name": "bad‮name"},
        {"description": "y" * 2001},
        {"conditions": {"email_consent": "unknown"}},
        {"conditions": {"preferred_languages": ["english"]}},
        {"conditions": {"owner_id": "not-an-id"}},
        {"conditions": {"primary_only": "yes"}},
    ],
)
def test_invalid_input_is_refused_with_422(api, auth, changes) -> None:
    assert code_of(create(api, auth, **changes))[0] == 422


def test_a_bad_preview_is_refused_too(api, auth) -> None:
    response = api.post(
        PREVIEW,
        json={"conditions": {"tenant_id": str(uuid.uuid4())}},
        headers=auth("alpha.manager"),
    )
    assert code_of(response)[0] == 422


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("tenant_id", str(uuid.uuid4())),
        ("created_by", str(uuid.uuid4())),
        ("archived_at", "2026-01-01T00:00:00Z"),
        ("id", str(uuid.uuid4())),
        ("version", 5),
    ],
)
def test_server_controlled_fields_cannot_be_sent(api, auth, world, field, value) -> None:
    response = create(api, auth, **{field: value})
    assert code_of(response)[0] == 422
    assert ok(api.get(URL, headers=auth("alpha.manager")))["total"] == 0


def test_a_duplicate_name_is_refused_ignoring_capitals(api, auth) -> None:
    made(api, auth, name="Festival List")
    assert code_of(create(api, auth, name="festival LIST"))[0] == 409


def test_an_update_that_changes_nothing_is_refused(api, auth) -> None:
    item = made(api, auth)
    response = api.patch(
        f"{URL}/{item['id']}",
        json={"version": 1, "name": "Hindi speakers"},
        headers=auth("alpha.manager"),
    )
    assert code_of(response)[0] == 422


def test_sending_and_clearing_a_description_together_is_refused(api, auth) -> None:
    item = made(api, auth, description="x")
    response = api.patch(
        f"{URL}/{item['id']}",
        json={"version": 1, "description": "y", "clear_description": True},
        headers=auth("alpha.manager"),
    )
    assert code_of(response)[0] == 422


def test_a_stale_version_is_a_conflict(api, auth) -> None:
    item = made(api, auth)
    ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={"version": 1, "name": "Second"},
            headers=auth("alpha.manager"),
        )
    )
    stale = api.patch(
        f"{URL}/{item['id']}", json={"version": 1, "name": "Third"}, headers=auth("alpha.manager")
    )
    assert code_of(stale)[0] == 409
    assert (
        code_of(
            api.post(
                f"{URL}/{item['id']}/archive", json={"version": 1}, headers=auth("alpha.manager")
            )
        )[0]
        == 409
    )


def test_an_archived_segment_cannot_be_changed_or_archived_again(api, auth) -> None:
    item = made(api, auth)
    archived = ok(
        api.post(f"{URL}/{item['id']}/archive", json={"version": 1}, headers=auth("alpha.manager"))
    )
    patch = api.patch(
        f"{URL}/{item['id']}",
        json={"version": archived["version"], "name": "Back"},
        headers=auth("alpha.manager"),
    )
    again = api.post(
        f"{URL}/{item['id']}/archive",
        json={"version": archived["version"]},
        headers=auth("alpha.manager"),
    )
    assert code_of(patch)[0] == 409 and code_of(again)[0] == 409


# --- roles -----------------------------------------------------------------------------------


@pytest.mark.parametrize("who", ["alpha.agent1", "alpha.support", "alpha.customer"])
def test_only_managers_and_administrators_may_use_segments(api, auth, who) -> None:
    item = made(api, auth)
    assert code_of(api.get(URL, headers=auth(who)))[0] == 403
    assert code_of(api.get(f"{URL}/{item['id']}", headers=auth(who)))[0] == 403
    assert code_of(api.post(PREVIEW, json={"conditions": {}}, headers=auth(who)))[0] == 403
    assert code_of(create(api, auth, who, name="Nope"))[0] == 403
    assert (
        code_of(
            api.patch(f"{URL}/{item['id']}", json={"version": 1, "name": "X"}, headers=auth(who))
        )[0]
        == 403
    )
    assert (
        code_of(api.post(f"{URL}/{item['id']}/archive", json={"version": 1}, headers=auth(who)))[0]
        == 403
    )


def test_the_service_refuses_an_agent_even_without_the_router(world, db_session) -> None:
    # The router already stops an agent; the service must not rely on that.
    agent = world.users["alpha.agent1"]
    principal = Principal(
        subject=agent.idp_subject,
        issuer=TEST_ISSUER,
        user_type="staff",
        roles=frozenset({Role.SALES_AGENT}),
        permissions=permissions_for(frozenset({Role.SALES_AGENT})),
        user_id=agent.id,
        tenant_id=agent.tenant_id,
    )
    bind_tenant(db_session, agent.tenant_id)
    with pytest.raises(ForbiddenError):
        segment_service.list_segments(db_session, principal)
    with pytest.raises(ForbiddenError):
        segment_service.preview(db_session, principal, {})
    with pytest.raises(ForbiddenError):
        segment_service.create_segment(
            db_session, principal, name="Nope", description=None, conditions={}
        )


def test_administrators_may_use_segments_too(api, auth) -> None:
    item = made(api, auth, "alpha.admin")
    ok(api.post(f"{URL}/{item['id']}/archive", json={"version": 1}, headers=auth("alpha.admin")))


def test_no_token_is_refused(api) -> None:
    assert api.get(URL).status_code == 401


# --- tenant isolation and ids ----------------------------------------------------------------


def test_another_organisation_sees_nothing_and_cannot_touch_anything(api, auth) -> None:
    item = made(api, auth)
    assert ok(api.get(URL, headers=auth("beta.admin")))["total"] == 0
    assert code_of(api.get(f"{URL}/{item['id']}", headers=auth("beta.admin")))[0] == 404
    patch = api.patch(
        f"{URL}/{item['id']}", json={"version": 1, "name": "Hijack"}, headers=auth("beta.admin")
    )
    assert code_of(patch)[0] == 404
    archive = api.post(
        f"{URL}/{item['id']}/archive", json={"version": 1}, headers=auth("beta.admin")
    )
    assert code_of(archive)[0] == 404
    assert (
        ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))["name"]
        == "Hindi speakers"
    )


def test_two_organisations_can_use_the_same_name(api, auth) -> None:
    made(api, auth)
    made(api, auth, "beta.admin")


def test_made_up_and_malformed_ids(api, auth) -> None:
    missing = uuid.uuid4()
    assert code_of(api.get(f"{URL}/{missing}", headers=auth("alpha.manager")))[0] == 404
    assert code_of(api.get(f"{URL}/not-an-id", headers=auth("alpha.manager")))[0] == 422
    assert (
        code_of(
            api.patch(
                f"{URL}/{missing}", json={"version": 1, "name": "X"}, headers=auth("alpha.manager")
            )
        )[0]
        == 404
    )
    assert (
        code_of(
            api.post(f"{URL}/{missing}/archive", json={"version": 1}, headers=auth("alpha.manager"))
        )[0]
        == 404
    )


def test_the_preview_path_is_not_mistaken_for_a_segment_id(api, auth) -> None:
    # Preview is POST only: a GET falls through to "one segment" and "preview" is not an id.
    assert code_of(api.get(PREVIEW, headers=auth("alpha.manager")))[0] == 422


def test_a_condition_cannot_name_another_organisations_owner_to_learn_about_it(
    api, auth, world, db_session
) -> None:
    seed_contacts(world, db_session)
    stranger = str(world.users["beta.agent"].id)
    counts = ok(
        api.post(
            PREVIEW, json={"conditions": {"owner_id": stranger}}, headers=auth("alpha.manager")
        )
    )
    assert counts["matching"] == 0


# --- audit -----------------------------------------------------------------------------------


def test_every_change_is_audited_without_copying_the_description(
    api, auth, world, db_session
) -> None:
    item = made(api, auth, description="Secret plan details")
    ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={"version": 1, "name": "Renamed", "description": "Other secret"},
            headers=auth("alpha.manager"),
        )
    )
    ok(api.post(f"{URL}/{item['id']}/archive", json={"version": 2}, headers=auth("alpha.admin")))

    bind_tenant(db_session, world.users["alpha.admin"].tenant_id)
    rows = list(
        db_session.scalars(
            select(AuditLog)
            .where(AuditLog.entity_type == "segment", AuditLog.entity_id == uuid.UUID(item["id"]))
            .order_by(AuditLog.seq)
        )
    )
    assert [r.action for r in rows] == ["segment.created", "segment.updated", "segment.archived"]
    assert rows[0].actor_user_id == world.users["alpha.manager"].id
    assert rows[2].actor_user_id == world.users["alpha.admin"].id
    assert rows[1].changes["fields"] == ["name", "description"]
    assert rows[1].changes["name"] == {"old": "Hindi speakers", "new": "Renamed"}
    assert "secret" not in str([r.changes for r in rows]).lower()


def test_refused_requests_write_no_audit_row(api, auth, world, db_session) -> None:
    assert code_of(create(api, auth, "alpha.agent1"))[0] == 403
    assert code_of(create(api, auth, name=""))[0] == 422
    bind_tenant(db_session, world.users["alpha.admin"].tenant_id)
    assert (
        db_session.scalars(select(AuditLog).where(AuditLog.entity_type == "segment")).first()
        is None
    )
