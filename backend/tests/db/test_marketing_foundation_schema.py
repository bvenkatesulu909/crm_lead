"""Marketing foundation, database layer (migration 0091, ADR 0043).

The rules are enforced by PostgreSQL itself, so these tests go straight to the database as the
restricted crm_app role (the one the API uses). Setup data that needs another role is built as
crm_owner.
"""

# ruff: noqa: F811 - the imported world fixture is used as a test parameter

import os
import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from alembic import command
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.db import bind_tenant, clear_tenant
from app.modules.communications.models import CommunicationConsent, EmailTemplate
from app.modules.contacts.models import Contact
from app.modules.leads.models import Lead
from app.modules.marketing.message_models import (
    CampaignMember,
    MarketingDeliveryEvent,
    MarketingMessage,
)
from app.modules.marketing.models import Campaign
from tests.db.conftest import alembic_config
from tests.db.test_quotes_api import world  # noqa: F401

NOW = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


Errors = type[Exception] | tuple[type[Exception], ...]


def refused(
    session: Session, make: Callable[[], Any], match: str, error: Errors = IntegrityError
) -> None:
    """Add the row ``make`` returns inside a savepoint and expect the database to refuse it; the
    savepoint keeps the test's transaction usable."""
    nested = session.begin_nested()
    with pytest.raises(error, match=match):
        session.add(make())
        session.flush()
    nested.rollback()


def refused_sql(
    session: Session, statement: str, match: str, error: Errors = ProgrammingError
) -> None:
    """Run SQL inside a savepoint and expect the database to refuse it."""
    nested = session.begin_nested()
    with pytest.raises(error, match=match):
        session.execute(text(statement))
    nested.rollback()


def _tenant(world: Any, who: str) -> uuid.UUID:
    tenant: uuid.UUID = world.users[who].tenant_id
    return tenant


def _campaign(world: Any, tenant: str = "alpha", name: str | None = None) -> Campaign:
    admin = world.users[f"{tenant}.admin"]
    return Campaign(
        tenant_id=admin.tenant_id,
        created_by=admin.id,
        name=name or f"Campaign {uuid.uuid4().hex[:8]}",
        channel="email",
    )


def _contact(world: Any, tenant: str = "alpha", **values: Any) -> Contact:
    return Contact(tenant_id=_tenant(world, f"{tenant}.admin"), last_name="Member", **values)


def _template(world: Any, tenant: str = "alpha") -> EmailTemplate:
    admin = world.users[f"{tenant}.admin"]
    return EmailTemplate(
        tenant_id=admin.tenant_id,
        name=f"Template {uuid.uuid4().hex[:8]}",
        subject="Hello",
        body="Body",
        created_by_user_id=admin.id,
    )


def _lead(committed_world: Session, world: Any, tenant: str = "alpha") -> Lead:
    """Leads have their own row-level rules, so they are made as crm_owner and committed."""
    lead = Lead(tenant_id=_tenant(world, f"{tenant}.admin"), last_name="Lead")
    committed_world.add(lead)
    committed_world.commit()
    return lead


def _set(world: Any, db_session: Session) -> SimpleNamespace:
    """A campaign, a second one, a contact, a template - all in tenant alpha, bound for crm_app."""
    bind_tenant(db_session, _tenant(world, "alpha.admin"))
    s = SimpleNamespace()
    s.campaign, s.other_campaign = _campaign(world), _campaign(world)
    s.contact, s.contact2, s.template = _contact(world), _contact(world), _template(world)
    db_session.add_all([s.campaign, s.other_campaign, s.contact, s.contact2, s.template])
    db_session.flush()
    return s


def _member(world: Any, campaign: Campaign, **values: Any) -> CampaignMember:
    base: dict[str, Any] = {
        "tenant_id": campaign.tenant_id,
        "campaign_id": campaign.id,
        "added_via": "segment",
    }
    base.update(values)
    return CampaignMember(**base)


def _message(member: CampaignMember, **values: Any) -> MarketingMessage:
    base: dict[str, Any] = {
        "tenant_id": member.tenant_id,
        "campaign_id": member.campaign_id,
        "member_id": member.id,
        "channel": "email",
        "to_address": "person@example.test",
        "subject": "Hello",
        "body": "Body",
    }
    base.update(values)
    return MarketingMessage(**base)


def _event(message: MarketingMessage, **values: Any) -> MarketingDeliveryEvent:
    base: dict[str, Any] = {
        "tenant_id": message.tenant_id,
        "message_id": message.id,
        "channel": "email",
        "event_type": "sent",
        "occurred_at": NOW,
    }
    base.update(values)
    return MarketingDeliveryEvent(**base)


def _chain(world: Any, db_session: Session):
    s = _set(world, db_session)
    s.member = _member(world, s.campaign, contact_id=s.contact.id)
    db_session.add(s.member)
    db_session.flush()
    s.message = _message(s.member)
    db_session.add(s.message)
    db_session.flush()
    return s


# --- campaign_members ------------------------------------------------------------------------


def test_a_member_is_a_contact_or_a_lead_and_starts_pending(
    world, db_session, committed_world
) -> None:
    s = _set(world, db_session)
    lead = _lead(committed_world, world)
    bind_tenant(db_session, _tenant(world, "alpha.admin"))
    contact_member = _member(world, s.campaign, contact_id=s.contact.id)
    lead_member = _member(world, s.campaign, lead_id=lead.id, added_via="lead_capture")
    db_session.add_all([contact_member, lead_member])
    db_session.flush()
    db_session.refresh(contact_member)
    assert contact_member.status == "pending" and contact_member.skip_reason is None


def test_a_member_needs_exactly_one_recipient(world, db_session, committed_world) -> None:
    s = _set(world, db_session)
    lead = _lead(committed_world, world)
    bind_tenant(db_session, _tenant(world, "alpha.admin"))
    refused(db_session, lambda: _member(world, s.campaign), "one_recipient")
    refused(
        db_session,
        lambda: _member(world, s.campaign, contact_id=s.contact.id, lead_id=lead.id),
        "one_recipient",
    )


@pytest.mark.parametrize(
    "values, rule",
    [
        ({"status": "deleted"}, "status_allowed"),
        ({"added_via": "magic"}, "added_via_allowed"),
        ({"skip_reason": "rude"}, "skip_reason_allowed"),
        ({"status": "skipped"}, "skipped_has_reason"),
        ({"skip_reason": "no_email"}, "skipped_has_reason"),
    ],
)
def test_member_values_are_checked(world, db_session, values, rule) -> None:
    s = _set(world, db_session)
    refused(db_session, lambda: _member(world, s.campaign, contact_id=s.contact.id, **values), rule)


def test_a_skipped_member_carries_its_reason(world, db_session) -> None:
    s = _set(world, db_session)
    db_session.add(
        _member(
            world, s.campaign, contact_id=s.contact.id, status="skipped", skip_reason="no_email"
        )
    )
    db_session.flush()


def test_a_person_is_a_member_of_a_campaign_once(world, db_session, committed_world) -> None:
    s = _set(world, db_session)
    lead = _lead(committed_world, world)
    bind_tenant(db_session, _tenant(world, "alpha.admin"))
    db_session.add_all(
        [
            _member(world, s.campaign, contact_id=s.contact.id),
            _member(world, s.campaign, lead_id=lead.id),
        ]
    )
    db_session.flush()
    refused(
        db_session,
        lambda: _member(world, s.campaign, contact_id=s.contact.id),
        "uq_campaign_members_contact",
    )
    refused(
        db_session, lambda: _member(world, s.campaign, lead_id=lead.id), "uq_campaign_members_lead"
    )
    # The same person may be in another campaign, and another person in this one.
    db_session.add_all(
        [
            _member(world, s.other_campaign, contact_id=s.contact.id),
            _member(world, s.campaign, contact_id=s.contact2.id),
        ]
    )
    db_session.flush()


def test_a_member_cannot_point_at_another_organisations_rows(world, db_session) -> None:
    s = _set(world, db_session)
    bind_tenant(db_session, _tenant(world, "beta.admin"))
    beta_campaign, beta_contact = _campaign(world, "beta"), _contact(world, "beta")
    db_session.add_all([beta_campaign, beta_contact])
    db_session.flush()
    bind_tenant(db_session, _tenant(world, "alpha.admin"))
    refused(
        db_session,
        lambda: _member(world, s.campaign, contact_id=beta_contact.id),
        "fk_campaign_members_tenant_id_contact_id_contacts",
    )
    refused(
        db_session,
        lambda: _member(
            world, beta_campaign, tenant_id=s.campaign.tenant_id, contact_id=s.contact.id
        ),
        "fk_campaign_members_tenant_id_campaign_id_campaigns",
    )


def test_members_are_never_deleted_but_can_change_status(world, db_session) -> None:
    s = _set(world, db_session)
    member = _member(world, s.campaign, contact_id=s.contact.id)
    db_session.add(member)
    db_session.flush()
    for statement in ("delete from campaign_members", "truncate campaign_members"):
        refused_sql(db_session, statement, "permission denied")
    member.status = "removed"
    db_session.flush()


# --- marketing_messages ----------------------------------------------------------------------


def test_a_message_starts_queued_and_the_channel_is_only_a_shape(world, db_session) -> None:
    s = _set(world, db_session)
    members = []
    for contact in (s.contact, s.contact2):
        members.append(_member(world, s.campaign, contact_id=contact.id))
    db_session.add_all(members)
    db_session.flush()
    first = _message(members[0])
    db_session.add(first)
    db_session.flush()
    db_session.refresh(first)
    assert first.status == "queued" and first.sent_at is None and first.seq > 0
    # A future channel needs no migration: the database accepts any well-formed code.
    for channel in ("whatsapp", "sms", "social_media"):
        db_session.add(_message(members[1], channel=channel))
    db_session.flush()
    refused(db_session, lambda: _message(members[1], channel="E-mail"), "channel_shape")
    refused(db_session, lambda: _message(members[1], channel="x"), "channel_shape")


def test_one_message_per_member_per_channel(world, db_session) -> None:
    s = _chain(world, db_session)
    refused(
        db_session, lambda: _message(s.member), "uq_marketing_messages_tenant_id_member_id_channel"
    )
    db_session.add(_message(s.member, channel="sms"))
    db_session.flush()


def test_a_message_must_use_a_member_of_its_own_campaign(world, db_session) -> None:
    s = _set(world, db_session)
    member = _member(world, s.campaign, contact_id=s.contact.id)
    db_session.add(member)
    db_session.flush()
    refused(
        db_session,
        lambda: _message(member, campaign_id=s.other_campaign.id),
        "fk_marketing_messages_tenant_id_campaign_id_member_id_",  # Postgres cuts long names at 63
    )


@pytest.mark.parametrize(
    "values, rule",
    [
        ({"status": "lost"}, "status_allowed"),
        ({"status": "sent"}, "sent_has_time"),
        ({"status": "delivered"}, "sent_has_time"),
        ({"status": "bounced"}, "sent_has_time"),
        ({"sent_at": NOW}, "sent_has_time"),
        ({"status": "failed", "sent_at": NOW}, "sent_has_time"),
        ({"error_code": "smtp_550"}, "error_only_if_failed"),
        ({"status": "delivered", "sent_at": NOW, "error_code": "x"}, "error_only_if_failed"),
        ({"provider_message_id": "abc"}, "provider_id_needs_provider"),
        ({"to_address": "not-an-address"}, "address_shape"),
        ({"to_address": "a b@example.test"}, "address_shape"),
        ({"subject": "   "}, "subject_valid"),
        ({"body": "  "}, "body_valid"),
        ({"body": "x" * 50_001}, "body_valid"),
    ],
)
def test_message_values_are_checked(world, db_session, values, rule) -> None:
    s = _set(world, db_session)
    member = _member(world, s.campaign, contact_id=s.contact.id)
    db_session.add(member)
    db_session.flush()
    refused(db_session, lambda: _message(member, **values), rule)


def test_sent_messages_carry_their_time_and_failed_ones_their_code(world, db_session) -> None:
    s = _set(world, db_session)
    members = [_member(world, s.campaign, contact_id=c.id) for c in (s.contact, s.contact2)]
    db_session.add_all(members)
    db_session.flush()
    db_session.add(
        _message(
            members[0],
            status="delivered",
            sent_at=NOW,
            provider="fake",
            provider_message_id="m-1",
        )
    )
    db_session.add(_message(members[1], status="failed", error_code="smtp_550"))
    db_session.flush()


def test_a_provider_message_id_is_unique_per_provider(world, db_session) -> None:
    s = _set(world, db_session)
    members = [_member(world, s.campaign, contact_id=c.id) for c in (s.contact, s.contact2)]
    db_session.add_all(members)
    db_session.flush()
    db_session.add(_message(members[0], provider="fake", provider_message_id="m-1"))
    db_session.flush()
    refused(
        db_session,
        lambda: _message(members[1], provider="fake", provider_message_id="m-1"),
        "uq_marketing_messages_provider_id",
    )
    db_session.add(_message(members[1], provider="other", provider_message_id="m-1"))
    db_session.flush()


def test_a_message_may_use_the_organisations_template_but_not_another(world, db_session) -> None:
    s = _set(world, db_session)
    member = _member(world, s.campaign, contact_id=s.contact.id)
    db_session.add(member)
    bind_tenant(db_session, _tenant(world, "beta.admin"))
    beta_template = _template(world, "beta")
    db_session.add(beta_template)
    db_session.flush()
    bind_tenant(db_session, _tenant(world, "alpha.admin"))
    db_session.flush()
    refused(
        db_session,
        lambda: _message(member, template_id=beta_template.id),
        "fk_marketing_messages_tenant_id_template_id_email_templates",
    )
    db_session.add(_message(member, template_id=s.template.id))
    db_session.flush()


def test_messages_are_never_deleted_but_their_status_can_change(world, db_session) -> None:
    s = _chain(world, db_session)
    for statement in ("delete from marketing_messages", "truncate marketing_messages"):
        refused_sql(db_session, statement, "permission denied")
    s.message.status = "sending"
    db_session.flush()


# --- marketing_delivery_events ---------------------------------------------------------------


def test_events_are_recorded_for_a_message(world, db_session) -> None:
    s = _chain(world, db_session)
    event = _event(s.message, provider_event_id="e-1", detail={"smtp": "250 ok"})
    db_session.add(event)
    db_session.flush()
    db_session.refresh(event)
    assert event.seq > 0 and event.received_at is not None
    plain = _event(s.message, event_type="queued")
    db_session.add(plain)
    db_session.flush()
    db_session.refresh(plain)
    assert plain.detail == {}


@pytest.mark.parametrize(
    "values, rule",
    [
        ({"event_type": "opened"}, "event_type_allowed"),
        ({"event_type": "clicked"}, "event_type_allowed"),
        ({"channel": "E-mail"}, "channel_shape"),
        ({"provider_event_id": "  "}, "provider_event_id_not_blank"),
        ({"detail": []}, "detail_is_object"),
        ({"detail": "text"}, "detail_is_object"),
        ({"detail": {"blob": secrets.token_hex(6000)}}, "detail_size"),
    ],
)
def test_event_values_are_checked(world, db_session, values, rule) -> None:
    s = _chain(world, db_session)
    refused(db_session, lambda: _event(s.message, **values), rule)


def test_a_repeated_provider_event_is_refused_but_unlabelled_ones_may_repeat(
    world, db_session
) -> None:
    s = _chain(world, db_session)
    db_session.add(_event(s.message, provider_event_id="e-1"))
    db_session.flush()
    refused(
        db_session,
        lambda: _event(s.message, provider_event_id="e-1"),
        "uq_marketing_delivery_events_provider_event",
    )
    db_session.add_all([_event(s.message), _event(s.message)])
    db_session.flush()


def test_events_are_insert_only(world, db_session) -> None:
    s = _chain(world, db_session)
    event = _event(s.message)
    db_session.add(event)
    db_session.flush()
    for statement in (
        "update marketing_delivery_events set event_type = 'failed'",
        "truncate marketing_delivery_events",
    ):
        refused_sql(db_session, statement, "permission denied")
    # A young event cannot be deleted either (the guard refuses before 365 days).
    refused_sql(
        db_session,
        "delete from marketing_delivery_events",
        "can be deleted only after 365 days",
        DBAPIError,
    )


def test_an_event_cannot_point_at_another_organisations_message(world, db_session) -> None:
    s = _chain(world, db_session)
    bind_tenant(db_session, _tenant(world, "beta.admin"))
    refused(
        db_session,
        lambda: MarketingDeliveryEvent(
            tenant_id=_tenant(world, "beta.admin"),
            message_id=s.message.id,
            channel="email",
            event_type="sent",
            occurred_at=NOW,
        ),
        "marketing_delivery_events",
        DBAPIError,
    )


# --- communication_consents ------------------------------------------------------------------


def _consent(world: Any, **values: Any) -> CommunicationConsent:
    base: dict[str, Any] = {
        "tenant_id": _tenant(world, "alpha.admin"),
        "channel": "email",
        "status": "granted",
        "source": "staff",
    }
    base.update(values)
    return CommunicationConsent(**base)


def test_consent_answers_are_recorded_for_a_contact_or_a_lead(
    world, db_session, committed_world
) -> None:
    s = _set(world, db_session)
    lead = _lead(committed_world, world)
    bind_tenant(db_session, _tenant(world, "alpha.admin"))
    first = _consent(world, contact_id=s.contact.id)
    second = _consent(world, contact_id=s.contact.id, status="withdrawn", source="unsubscribe_link")
    for_lead = _consent(world, lead_id=lead.id, source="website_chat", evidence="notice v3")
    db_session.add_all([first, second, for_lead])
    db_session.flush()
    db_session.refresh(first)
    db_session.refresh(second)
    assert first.recorded_at is not None and second.seq > first.seq
    # The newest answer is the current one.
    newest = db_session.scalars(
        select(CommunicationConsent)
        .where(CommunicationConsent.contact_id == s.contact.id)
        .order_by(CommunicationConsent.seq.desc())
    ).first()
    assert newest is not None and newest.status == "withdrawn"


def test_a_consent_answer_has_exactly_one_subject(world, db_session, committed_world) -> None:
    s = _set(world, db_session)
    lead = _lead(committed_world, world)
    bind_tenant(db_session, _tenant(world, "alpha.admin"))
    refused(db_session, lambda: _consent(world), "one_subject")
    refused(
        db_session,
        lambda: _consent(world, contact_id=s.contact.id, lead_id=lead.id),
        "one_subject",
    )


@pytest.mark.parametrize(
    "values, rule",
    [
        ({"status": "unknown"}, "status_allowed"),
        ({"status": "yes"}, "status_allowed"),
        ({"source": "guess"}, "source_allowed"),
        ({"channel": "E-mail"}, "channel_shape"),
        ({"evidence": "  "}, "evidence_valid"),
    ],
)
def test_consent_values_are_checked(world, db_session, values, rule) -> None:
    s = _set(world, db_session)
    refused(db_session, lambda: _consent(world, contact_id=s.contact.id, **values), rule)


def test_consent_can_be_recorded_for_a_future_channel_without_a_migration(
    world, db_session
) -> None:
    s = _set(world, db_session)
    for channel in ("whatsapp", "sms", "social_media"):
        db_session.add(_consent(world, contact_id=s.contact.id, channel=channel))
    db_session.flush()


def test_the_consent_ledger_is_append_only(world, db_session) -> None:
    s = _set(world, db_session)
    db_session.add(_consent(world, contact_id=s.contact.id))
    db_session.flush()
    for statement in (
        "update communication_consents set status = 'withdrawn'",
        "delete from communication_consents",
        "truncate communication_consents",
    ):
        refused_sql(db_session, statement, "permission denied")


def test_a_consent_cannot_point_at_another_organisations_contact_or_user(world, db_session) -> None:
    s = _set(world, db_session)
    refused(
        db_session,
        lambda: _consent(
            world, contact_id=s.contact.id, recorded_by_user_id=world.users["beta.admin"].id
        ),
        "fk_communication_consents_tenant_id_recorded_by_user_id_users",
    )
    bind_tenant(db_session, _tenant(world, "beta.admin"))
    beta_contact = _contact(world, "beta")
    db_session.add(beta_contact)
    db_session.flush()
    bind_tenant(db_session, _tenant(world, "alpha.admin"))
    refused(
        db_session,
        lambda: _consent(world, contact_id=beta_contact.id),
        "fk_communication_consents_tenant_id_contact_id_contacts",
    )


# --- all four tables: row-level security -----------------------------------------------------

TABLES = (
    "campaign_members",
    "marketing_messages",
    "marketing_delivery_events",
    "communication_consents",
)


@pytest.mark.parametrize("table", TABLES)
def test_row_level_security_is_enabled_and_forced_with_one_tenant_policy(
    world, db_session, table
) -> None:
    row = db_session.execute(
        text("select relrowsecurity, relforcerowsecurity from pg_class where relname = :t"),
        {"t": table},
    ).one()
    assert tuple(row) == (True, True)
    policies = db_session.execute(
        text("select policyname from pg_policies where tablename = :t"), {"t": table}
    ).scalars()
    assert list(policies) == [f"{table}_tenant_isolation"]


def test_another_organisation_sees_none_of_it(world, db_session) -> None:
    s = _chain(world, db_session)
    db_session.add(_event(s.message))
    db_session.add(_consent(world, contact_id=s.contact.id))
    db_session.flush()
    bind_tenant(db_session, _tenant(world, "beta.admin"))
    for model in (CampaignMember, MarketingMessage, MarketingDeliveryEvent, CommunicationConsent):
        assert db_session.scalars(select(model)).all() == [], model
    clear_tenant(db_session)
    for model in (CampaignMember, MarketingMessage, MarketingDeliveryEvent, CommunicationConsent):
        assert db_session.scalars(select(model)).all() == [], model  # no tenant: nothing at all


# --- lead attribution ------------------------------------------------------------------------


def test_a_lead_can_name_the_campaign_that_brought_it_in(world, committed_world: Session) -> None:
    own = _campaign(world)
    committed_world.add(own)
    committed_world.commit()
    lead = Lead(
        tenant_id=own.tenant_id, last_name="Attributed", source="web", source_campaign_id=own.id
    )
    committed_world.add(lead)
    committed_world.commit()
    plain = Lead(tenant_id=own.tenant_id, last_name="No campaign")
    committed_world.add(plain)
    committed_world.commit()
    fetched = committed_world.get(Lead, plain.id)
    assert fetched is not None and fetched.source_campaign_id is None


def test_a_lead_cannot_name_another_organisations_campaign(world, committed_world: Session) -> None:
    beta_campaign = _campaign(world, "beta")
    committed_world.add(beta_campaign)
    committed_world.commit()
    committed_world.add(
        Lead(
            tenant_id=_tenant(world, "alpha.admin"),
            last_name="Crossed",
            source_campaign_id=beta_campaign.id,
        )
    )
    with pytest.raises(IntegrityError, match="fk_leads_tenant_id_source_campaign_id_campaigns"):
        committed_world.commit()
    committed_world.rollback()


# --- the starting rows of the ledger ---------------------------------------------------------


def test_the_ledger_starts_from_the_answers_contacts_already_have(migrated_database: str) -> None:
    """Go back one step, add contacts with each kind of answer, come forward again: contacts that
    said yes or no get one starting row each (with their own date); unknown ones get none."""
    config = alembic_config(migrated_database)
    command.downgrade(config, "0090")
    engine = create_engine(migrated_database, poolclass=NullPool)
    suffix = uuid.uuid4().hex[:8]
    try:
        with engine.begin() as connection:
            tenant_id = connection.execute(
                text("insert into tenants (slug, name) values (:s, 'Backfill') returning id"),
                {"s": f"backfill-{suffix}"},
            ).scalar_one()
            for name, consent in (("Yes", "granted"), ("No", "withdrawn"), ("Unknown", "unknown")):
                connection.execute(
                    text(
                        "insert into contacts"
                        " (tenant_id, last_name, email_consent, email_consent_at)"
                        " values (:t, :n, cast(:c as varchar),"
                        " case when cast(:c as varchar) = 'unknown' then null"
                        " else timestamptz '2026-03-04 05:06:07+00' end)"
                    ),
                    {"t": tenant_id, "n": name, "c": consent},
                )
        command.upgrade(config, "head")
        with engine.begin() as connection:
            rows = connection.execute(
                text(
                    "select c.last_name, l.channel, l.status, l.source, l.recorded_at,"
                    " l.lead_id is null as for_contact"
                    " from communication_consents l join contacts c"
                    " on c.tenant_id = l.tenant_id and c.id = l.contact_id"
                    " where l.tenant_id = :t order by c.last_name"
                ),
                {"t": tenant_id},
            ).all()
        assert [(r.last_name, r.channel, r.status, r.source, r.for_contact) for r in rows] == [
            ("No", "email", "withdrawn", "migration", True),
            ("Yes", "email", "granted", "migration", True),
        ]
        assert all(r.recorded_at == datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC) for r in rows)
    finally:
        with engine.begin() as connection:
            connection.execute(text("truncate tenants cascade"))
        engine.dispose()
        if os.environ.get("CRM_KEEP_SCHEMA") != "1":
            command.upgrade(config, "head")
