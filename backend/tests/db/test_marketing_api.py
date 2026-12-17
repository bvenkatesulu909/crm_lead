# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""Marketing campaigns through the real API (Sprint 1): create, list, read, change, status flow,
archive; who may do what; what an agent can see; tenant isolation; made-up and tampered ids;
audit entries."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.core.audit import AuditLog
from app.core.db import bind_tenant
from tests.db.test_quotes_api import api, auth, code_of, ok, world

URL = "/api/v1/marketing/campaigns"
SUMMARY = "/api/v1/marketing/summary"
BODY: dict[str, Any] = {"name": "Diwali offer", "channel": "email"}


def create(api: Any, auth: Any, who: str = "alpha.manager", **changes: Any) -> Any:
    return api.post(URL, json=BODY | changes, headers=auth(who))


def made(api: Any, auth: Any, who: str = "alpha.manager", **changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = ok(create(api, auth, who, **changes), 201)
    return body


def move(api: Any, auth: Any, item: dict[str, Any], status: str, who: str = "alpha.manager") -> Any:
    return api.post(
        f"{URL}/{item['id']}/status",
        json={"version": item["version"], "status": status},
        headers=auth(who),
    )


def _ready_for_approval(api: Any, auth: Any, item: dict[str, Any]) -> dict[str, Any]:
    """A campaign can be sent for approval only with a start date and an audience."""
    changes: dict[str, Any] = {}
    if item["start_date"] is None:
        changes["start_date"] = "2026-12-20"
    if item["segment_id"] is None:
        segment = ok(
            api.post(
                "/api/v1/marketing/segments",
                json={"name": f"Audience {uuid.uuid4().hex[:8]}", "conditions": {}},
                headers=auth("alpha.manager"),
            ),
            201,
        )
        changes["segment_id"] = segment["id"]
    if item.get("template_id") is None:
        # The words are frozen when a campaign is sent for approval, so a template is required.
        changes["template_id"] = ok(
            api.post(
                "/api/v1/communications/templates",
                json={
                    "name": f"Offer {uuid.uuid4().hex[:8]}",
                    "subject": "Hello {{recipient.first_name}}",
                    "body": "A short offer.",
                },
                headers=auth("alpha.manager"),
            ),
            201,
        )["id"]
    if not changes:
        return item
    body: dict[str, Any] = ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={"version": item["version"], **changes},
            headers=auth("alpha.manager"),
        )
    )
    return body


def approve_flow(api: Any, auth: Any, item: dict[str, Any]) -> dict[str, Any]:
    """Draft -> approved ("scheduled"): one manager sends it, a different one approves."""
    item = _ready_for_approval(api, auth, item)
    sent = ok(
        api.post(
            f"{URL}/{item['id']}/submit",
            json={"version": item["version"]},
            headers=auth("alpha.manager"),
        )
    )
    body: dict[str, Any] = ok(
        api.post(
            f"{URL}/{item['id']}/approve",
            json={"version": sent["version"]},
            headers=auth("alpha.manager2"),
        )
    )
    return body


def moved(
    api: Any, auth: Any, item: dict[str, Any], status: str, who: str = "alpha.manager"
) -> dict[str, Any]:
    """Move a campaign. "scheduled" and "active" from a draft go through the approval, since
    no plain status move reaches them."""
    if status in ("scheduled", "active") and item["status"] == "draft":
        item = approve_flow(api, auth, item)
        if status == "scheduled":
            return item
    body: dict[str, Any] = ok(move(api, auth, item, status, who))
    return body


def active(api: Any, auth: Any, **changes: Any) -> dict[str, Any]:
    item = made(api, auth, **changes)
    return moved(api, auth, item, "active")


# --- happy path ------------------------------------------------------------------------------


def test_create_read_and_list(api, auth) -> None:
    item = made(api, auth, description="  Festive season  ", start_date="2026-11-01")
    assert item["name"] == "Diwali offer"
    assert item["description"] == "Festive season"
    assert item["status"] == "draft" and item["version"] == 1
    assert item["channel"] == "email" and item["archived_at"] is None
    assert item["start_date"] == "2026-11-01" and item["end_date"] is None
    assert ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))["id"] == item["id"]
    page = ok(api.get(URL, headers=auth("alpha.manager")))
    assert [c["id"] for c in page["items"]] == [item["id"]]
    assert (page["total"], page["limit"], page["offset"]) == (1, 25, 0)


def test_the_channel_defaults_to_email_and_the_creator_is_the_caller(api, auth, world) -> None:
    item = ok(api.post(URL, json={"name": "No channel given"}, headers=auth("alpha.admin")), 201)
    assert item["channel"] == "email"
    assert item["created_by"] == str(world.users["alpha.admin"].id)


def test_update_details_and_clear_optional_fields(api, auth) -> None:
    item = made(api, auth, description="Old", start_date="2026-11-01", end_date="2026-11-30")
    changed = ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={
                "version": 1,
                "name": " Diwali offer 2026 ",
                "clear": ["description", "end_date"],
            },
            headers=auth("alpha.manager"),
        )
    )
    assert changed["name"] == "Diwali offer 2026"
    assert changed["description"] is None and changed["end_date"] is None
    assert changed["start_date"] == "2026-11-01"
    assert changed["version"] == 2


def test_the_full_status_flow(api, auth) -> None:
    item = made(api, auth, start_date="2026-11-01")
    for status in ("scheduled", "active", "paused", "active", "completed"):
        item = moved(api, auth, item, status)
        assert item["status"] == status
    archived = moved(api, auth, item, "archived", "alpha.admin")
    assert archived["status"] == "archived" and archived["archived_at"] is not None
    restored = moved(api, auth, archived, "draft", "alpha.admin")
    assert restored["status"] == "draft" and restored["archived_at"] is None


# --- validation ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        {"name": ""},
        {"name": "   "},
        {"name": "x" * 121},
        {"name": "hid​den"},
        {"description": "x" * 2001},
        {"start_date": "2026-12-02", "end_date": "2026-12-01"},
        {"start_date": "not-a-date"},
        {"channel": "tiktok"},
        {"channel": "E-mail!"},
    ],
)
def test_invalid_input_is_refused_with_422(api, auth, changes) -> None:
    assert code_of(create(api, auth, **changes))[0] == 422
    assert ok(api.get(URL, headers=auth("alpha.manager")))["items"] == []


@pytest.mark.parametrize("channel", ["sms", "whatsapp", "social_media"])
def test_planned_channels_are_refused_with_a_clear_code(api, auth, channel) -> None:
    assert code_of(create(api, auth, channel=channel)) == (422, "channel_not_available")


@pytest.mark.parametrize(
    "field, value",
    [
        ("tenant_id", str(uuid.uuid4())),
        ("created_by", str(uuid.uuid4())),
        ("status", "active"),
        ("archived_at", "2026-01-01T00:00:00Z"),
        ("version", 5),
        ("id", str(uuid.uuid4())),
    ],
)
def test_server_controlled_fields_cannot_be_sent(api, auth, world, field, value) -> None:
    assert code_of(create(api, auth, **{field: value}))[0] == 422
    item = made(api, auth)
    assert item["status"] == "draft" and item["created_by"] == str(world.users["alpha.manager"].id)
    if field == "version":  # on a change the version is the (allowed) conflict check
        return
    patch = {"version": 1, "name": "Other", field: value}
    assert (
        code_of(api.patch(f"{URL}/{item['id']}", json=patch, headers=auth("alpha.manager")))[0]
        == 422
    )


def test_a_duplicate_name_is_refused_ignoring_capitals(api, auth) -> None:
    made(api, auth, name="Spring Sale")
    assert code_of(create(api, auth, name="spring  SALE")) == (409, "campaign_name_taken")
    other = made(api, auth, name="Summer Sale")
    patch = {"version": 1, "name": "SPRING SALE"}
    assert code_of(
        api.patch(f"{URL}/{other['id']}", json=patch, headers=auth("alpha.manager"))
    ) == (
        409,
        "campaign_name_taken",
    )


def test_an_update_that_changes_nothing_is_refused(api, auth) -> None:
    item = made(api, auth)
    same = {"version": 1, "name": "Diwali offer"}
    assert code_of(api.patch(f"{URL}/{item['id']}", json=same, headers=auth("alpha.manager"))) == (
        422,
        "invalid_campaign",
    )


def test_only_description_and_dates_can_be_cleared(api, auth) -> None:
    item = made(api, auth)
    for clear in (["name"], ["channel"], ["status"]):
        patch = {"version": 1, "clear": clear}
        assert code_of(
            api.patch(f"{URL}/{item['id']}", json=patch, headers=auth("alpha.manager"))
        ) == (422, "invalid_campaign")


def test_a_planned_channel_cannot_be_chosen_by_an_update(api, auth) -> None:
    item = made(api, auth)
    patch = {"version": 1, "channel": "sms"}
    assert code_of(api.patch(f"{URL}/{item['id']}", json=patch, headers=auth("alpha.manager"))) == (
        422,
        "channel_not_available",
    )


# --- status rules ----------------------------------------------------------------------------


def test_sending_for_approval_needs_a_start_date_and_an_audience(api, auth) -> None:
    item = made(api, auth)
    submit = f"{URL}/{item['id']}/submit"
    body = {"version": item["version"]}
    assert code_of(api.post(submit, json=body, headers=auth("alpha.manager"))) == (
        422,
        "invalid_campaign",
    )
    dated = ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={"version": 1, "start_date": "2026-12-20"},
            headers=auth("alpha.manager"),
        )
    )
    assert code_of(
        api.post(submit, json={"version": dated["version"]}, headers=auth("alpha.manager"))
    ) == (422, "invalid_campaign")  # still no audience
    assert moved(api, auth, dated, "active")["status"] == "active"


def test_a_plain_status_move_cannot_skip_the_approval(api, auth) -> None:
    item = made(api, auth, start_date="2026-12-20")
    for target in ("scheduled", "active", "pending_approval"):
        assert code_of(move(api, auth, item, target))[0] == 409
    assert ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))["status"] == "draft"


def test_editing_a_scheduled_campaign_sends_it_back_to_draft(api, auth) -> None:
    item = moved(api, auth, made(api, auth, start_date="2026-11-01"), "scheduled")
    assert item["approved_by"] is not None and item["submitted_by"] is not None
    edited = ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={"version": item["version"], "name": "Changed after approval"},
            headers=auth("alpha.manager"),
        )
    )
    assert edited["status"] == "draft"
    assert edited["approved_by"] is None and edited["submitted_by"] is None


@pytest.mark.parametrize(
    "path, bad",
    [
        (("scheduled",), "paused"),
        ((), "completed"),
        (("active",), "draft"),
        (("active",), "archived"),  # finish it first
        (("active", "completed"), "active"),
    ],
)
def test_impossible_status_moves_are_refused(api, auth, path, bad) -> None:
    item = made(api, auth, start_date="2026-11-01")
    for step in path:
        item = moved(api, auth, item, step)
    assert code_of(move(api, auth, item, bad, "alpha.admin")) == (409, "invalid_status_move")


def test_an_unknown_status_is_refused(api, auth) -> None:
    item = made(api, auth)
    assert code_of(move(api, auth, item, "deleted")) == (422, "invalid_campaign")


def test_a_stale_version_is_a_conflict(api, auth) -> None:
    item = made(api, auth)
    moved(api, auth, item, "active")
    assert code_of(move(api, auth, item, "paused")) == (409, "version_conflict")
    patch = {"version": 1, "name": "Late edit"}
    assert code_of(api.patch(f"{URL}/{item['id']}", json=patch, headers=auth("alpha.manager"))) == (
        409,
        "version_conflict",
    )


def test_completed_and_archived_campaigns_cannot_be_edited(api, auth) -> None:
    item = moved(api, auth, active(api, auth), "completed")
    patch = {"version": item["version"], "name": "Edited"}
    assert code_of(api.patch(f"{URL}/{item['id']}", json=patch, headers=auth("alpha.manager"))) == (
        409,
        "campaign_not_editable",
    )
    archived = moved(api, auth, item, "archived", "alpha.admin")
    patch = {"version": archived["version"], "name": "Edited"}
    assert code_of(
        api.patch(f"{URL}/{archived['id']}", json=patch, headers=auth("alpha.admin"))
    ) == (
        409,
        "campaign_not_editable",
    )


def test_restoring_is_refused_when_the_name_was_taken_meanwhile(api, auth) -> None:
    first = made(api, auth, name="Spring Sale")
    archived = moved(api, auth, first, "archived", "alpha.admin")
    made(api, auth, name="Spring Sale")
    assert code_of(move(api, auth, archived, "draft", "alpha.admin")) == (
        409,
        "campaign_name_taken",
    )


def test_an_archived_campaign_frees_its_name(api, auth) -> None:
    first = made(api, auth, name="Spring Sale")
    moved(api, auth, first, "archived", "alpha.admin")
    made(api, auth, name="Spring Sale")


# --- roles -----------------------------------------------------------------------------------


@pytest.mark.parametrize("who", ["alpha.support", "alpha.customer"])
def test_support_and_portal_users_have_no_marketing_access(api, auth, who) -> None:
    item = made(api, auth)
    assert code_of(api.get(URL, headers=auth(who)))[0] == 403
    assert code_of(api.get(f"{URL}/{item['id']}", headers=auth(who)))[0] == 403
    assert code_of(api.get(SUMMARY, headers=auth(who)))[0] == 403
    assert code_of(create(api, auth, who, name="Nope"))[0] == 403


def test_no_token_is_refused(api) -> None:
    assert api.get(URL).status_code == 401
    assert api.post(URL, json=BODY).status_code == 401
    assert api.get(SUMMARY).status_code == 401


def test_agents_cannot_create_change_or_move_campaigns(api, auth) -> None:
    item = active(api, auth)
    assert code_of(create(api, auth, "alpha.agent1", name="Agent idea"))[0] == 403
    patch = {"version": item["version"], "name": "Hijack"}
    assert (
        code_of(api.patch(f"{URL}/{item['id']}", json=patch, headers=auth("alpha.agent1")))[0]
        == 403
    )
    assert code_of(move(api, auth, item, "paused", "alpha.agent1"))[0] == 403
    assert (
        ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))["name"] == "Diwali offer"
    )


def test_agents_see_active_campaigns_only(api, auth) -> None:
    draft = made(api, auth, name="Draft one")
    scheduled = moved(
        api, auth, made(api, auth, name="Scheduled one", start_date="2026-12-01"), "scheduled"
    )
    live = active(api, auth, name="Live one")
    paused = moved(api, auth, active(api, auth, name="Paused one"), "paused")
    done = moved(api, auth, active(api, auth, name="Done one"), "completed")
    archived = moved(api, auth, made(api, auth, name="Archived one"), "archived", "alpha.admin")

    names = [c["name"] for c in ok(api.get(URL, headers=auth("alpha.agent1")))["items"]]
    assert names == ["Live one"]
    for hidden in (draft, scheduled, paused, done, archived):
        assert code_of(api.get(f"{URL}/{hidden['id']}", headers=auth("alpha.agent1"))) == (
            404,
            "campaign_not_found",
        )
    assert ok(api.get(f"{URL}/{live['id']}", headers=auth("alpha.agent1")))["id"] == live["id"]


def test_agents_cannot_widen_the_list_with_filters(api, auth) -> None:
    made(api, auth, name="Draft one")
    active(api, auth, name="Live one")
    for query in ("?status=draft", "?status=archived", "?q=draft"):
        assert ok(api.get(URL + query, headers=auth("alpha.agent1")))["items"] == []
    for query in ("?status=active", "?include_archived=true"):
        page = ok(api.get(URL + query, headers=auth("alpha.agent1")))
        assert [c["name"] for c in page["items"]] == ["Live one"]


def test_an_agent_loses_sight_of_a_campaign_when_it_is_paused(api, auth) -> None:
    item = active(api, auth)
    assert code_of(api.get(f"{URL}/{item['id']}", headers=auth("alpha.agent1")))[0] == 200
    moved(api, auth, item, "paused")
    assert code_of(api.get(f"{URL}/{item['id']}", headers=auth("alpha.agent1")))[0] == 404


def test_managers_see_everything_except_archived_by_default(api, auth) -> None:
    made(api, auth, name="Draft one")
    active(api, auth, name="Live one")
    moved(api, auth, made(api, auth, name="Old one"), "archived", "alpha.admin")

    def names(who: str, q: str = "") -> list[str]:
        items = ok(api.get(URL + q, headers=auth(who)))["items"]
        return sorted(c["name"] for c in items)

    assert names("alpha.manager") == ["Draft one", "Live one"]
    assert names("alpha.admin") == ["Draft one", "Live one"]
    assert names("alpha.manager", "?include_archived=true") == ["Draft one", "Live one", "Old one"]
    assert names("alpha.manager", "?status=archived") == ["Old one"]


def test_managers_schedule_but_only_admins_archive_and_restore(api, auth) -> None:
    item = made(api, auth, start_date="2026-12-01")
    assert moved(api, auth, item, "scheduled")["status"] == "scheduled"
    assert (
        code_of(move(api, auth, made(api, auth, name="Two"), "archived", "alpha.manager"))[0] == 403
    )
    archived = moved(api, auth, made(api, auth, name="Three"), "archived", "alpha.admin")
    assert code_of(move(api, auth, archived, "draft", "alpha.manager")) == (403, "forbidden")
    assert moved(api, auth, archived, "draft", "alpha.admin")["status"] == "draft"


def test_a_manager_who_may_not_archive_does_not_learn_the_move_rules(api, auth) -> None:
    item = active(api, auth)  # active -> archived is not a legal move at all
    assert code_of(move(api, auth, item, "archived", "alpha.manager")) == (
        409,
        "invalid_status_move",
    )


# --- listing ---------------------------------------------------------------------------------


def test_list_filters_search_and_paging(api, auth) -> None:
    for n in range(5):
        made(api, auth, name=f"Campaign {n}")
    active(api, auth, name="100%_literal")
    first = ok(api.get(URL + "?limit=4&offset=0", headers=auth("alpha.manager")))
    second = ok(api.get(URL + "?limit=4&offset=4", headers=auth("alpha.manager")))
    assert first["total"] == second["total"] == 6
    assert len(first["items"]) == 4 and len(second["items"]) == 2
    ids = [c["id"] for c in first["items"] + second["items"]]
    assert len(set(ids)) == 6
    assert ok(api.get(URL + "?status=active", headers=auth("alpha.manager")))["total"] == 1
    assert ok(api.get(URL + "?channel=email", headers=auth("alpha.manager")))["total"] == 6
    assert ok(api.get(URL + "?channel=sms", headers=auth("alpha.manager")))["total"] == 0
    assert ok(api.get(URL + "?q=campaign 3", headers=auth("alpha.manager")))["total"] == 1
    # LIKE wildcards in the search text are literal characters, not patterns.
    assert ok(api.get(URL + "?q=%25_", headers=auth("alpha.manager")))["total"] == 1
    assert ok(api.get(URL + "?q=%25", headers=auth("alpha.manager")))["total"] == 1
    assert ok(api.get(URL + "?q=_", headers=auth("alpha.manager")))["total"] == 1


@pytest.mark.parametrize("query", ["?limit=0", "?limit=101", "?offset=-1", "?status=deleted"])
def test_bad_list_parameters_are_refused(api, auth, query) -> None:
    assert code_of(api.get(URL + query, headers=auth("alpha.manager")))[0] == 422


def test_summary_counts_by_status_and_lists_the_channels(api, auth) -> None:
    made(api, auth, name="One")
    active(api, auth, name="Two")
    active(api, auth, name="Three")
    manager = ok(api.get(SUMMARY, headers=auth("alpha.manager")))
    assert manager["total"] == 3 and manager["by_status"] == {"draft": 1, "active": 2}
    assert {c["code"]: c["available"] for c in manager["channels"]} == {
        "email": True,
        "sms": False,
        "whatsapp": False,
        "social_media": False,
    }
    agent = ok(api.get(SUMMARY, headers=auth("alpha.agent1")))
    assert agent["total"] == 2 and agent["by_status"] == {"active": 2}


# --- tenant isolation and made-up ids --------------------------------------------------------


def test_another_organisation_sees_nothing_and_cannot_touch_anything(api, auth) -> None:
    item = active(api, auth)
    for who in ("beta.admin", "beta.agent"):
        assert ok(api.get(URL, headers=auth(who)))["items"] == []
        assert code_of(api.get(f"{URL}/{item['id']}", headers=auth(who)))[0] == 404
    assert ok(api.get(SUMMARY, headers=auth("beta.admin")))["total"] == 0
    patch = {"version": item["version"], "name": "Stolen"}
    assert code_of(api.patch(f"{URL}/{item['id']}", json=patch, headers=auth("beta.admin"))) == (
        404,
        "campaign_not_found",
    )
    assert code_of(move(api, auth, item, "paused", "beta.admin")) == (404, "campaign_not_found")
    assert ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))["status"] == "active"


def test_two_organisations_can_use_the_same_name(api, auth) -> None:
    made(api, auth, name="Spring Sale")
    made(api, auth, "beta.admin", name="Spring Sale")


def test_made_up_and_malformed_ids(api, auth) -> None:
    missing = uuid.uuid4()
    assert code_of(api.get(f"{URL}/{missing}", headers=auth("alpha.manager"))) == (
        404,
        "campaign_not_found",
    )
    patch = {"version": 1, "name": "X"}
    assert (
        code_of(api.patch(f"{URL}/{missing}", json=patch, headers=auth("alpha.manager")))[0] == 404
    )
    status = {"version": 1, "status": "active"}
    assert (
        code_of(api.post(f"{URL}/{missing}/status", json=status, headers=auth("alpha.manager")))[0]
        == 404
    )
    assert code_of(api.get(f"{URL}/not-an-id", headers=auth("alpha.manager")))[0] == 422


def test_the_summary_path_is_not_mistaken_for_a_campaign_id(api, auth) -> None:
    assert (
        api.get("/api/v1/marketing/campaigns/summary", headers=auth("alpha.manager")).status_code
        == 422
    )


# --- audit -----------------------------------------------------------------------------------


def test_every_change_is_audited_without_copying_the_description(
    api, auth, world, db_session
) -> None:
    item = made(api, auth, description="Secret plan details", start_date="2026-11-01")
    ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={"version": 1, "name": "Renamed", "description": "Other secret"},
            headers=auth("alpha.manager"),
        )
    )
    current = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))
    current = moved(api, auth, current, "scheduled")
    current = moved(api, auth, current, "active")
    current = moved(api, auth, current, "completed")
    current = moved(api, auth, current, "archived", "alpha.admin")
    moved(api, auth, current, "draft", "alpha.admin")

    bind_tenant(db_session, world.users["alpha.admin"].tenant_id)
    rows = list(
        db_session.scalars(
            select(AuditLog)
            .where(AuditLog.entity_type == "campaign", AuditLog.entity_id == uuid.UUID(item["id"]))
            .order_by(AuditLog.seq)
        )
    )
    assert [r.action for r in rows] == [
        "campaign.created",
        "campaign.updated",
        "campaign.updated",  # the helper adds an audience before sending for approval
        "campaign.submitted",
        "campaign.approved",
        "campaign.status_changed",
        "campaign.status_changed",
        "campaign.archived",
        "campaign.restored",
    ]
    assert rows[0].actor_user_id == world.users["alpha.manager"].id
    assert rows[7].actor_user_id == world.users["alpha.admin"].id
    assert rows[3].actor_user_id == world.users["alpha.manager"].id
    assert rows[4].actor_user_id == world.users["alpha.manager2"].id
    assert rows[1].changes["fields"] == ["name", "description"]
    assert rows[1].changes["name"] == {"old": "Diwali offer", "new": "Renamed"}
    assert rows[7].changes == {"status": {"old": "completed", "new": "archived"}}
    assert "secret" not in str([r.changes for r in rows]).lower()


def test_refused_requests_write_no_audit_row(api, auth, world, db_session) -> None:
    assert code_of(create(api, auth, "alpha.agent1"))[0] == 403
    assert code_of(create(api, auth, name=""))[0] == 422
    bind_tenant(db_session, world.users["alpha.admin"].tenant_id)
    assert (
        db_session.scalars(select(AuditLog).where(AuditLog.entity_type == "campaign")).all() == []
    )
