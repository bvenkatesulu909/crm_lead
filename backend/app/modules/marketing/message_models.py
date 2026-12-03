"""Campaign members, marketing messages and delivery events (ADR 0043).

Three tenant tables. Every reference to another table is a composite key
``(tenant_id, other_id)``, so the database itself refuses another organisation's row.
The application role has no DELETE on members or messages (they are marked ``removed`` or
``suppressed`` instead); delivery events are insert-only (see migration 0091). ``channel`` is only
a shape check, so a new channel needs no migration.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKeyConstraint,
    Identity,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, TenantOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.marketing import message_rules as mr
from app.modules.marketing import rules

CHANNEL_SHAPE = f"channel ~ '{rules.CHANNEL_PATTERN}'"


def _fk(column: str, table: str) -> ForeignKeyConstraint:
    """A tenant-scoped reference: the other row must belong to the same organisation."""
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], ondelete="RESTRICT"
    )


class CampaignMember(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    """One recipient of one campaign: a contact or a lead (exactly one)."""

    __tablename__ = "campaign_members"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        # Lets a message prove that its member belongs to the message's own campaign.
        UniqueConstraint("tenant_id", "campaign_id", "id"),
        _fk("campaign_id", "campaigns"),
        _fk("contact_id", "contacts"),
        _fk("lead_id", "leads"),
        CheckConstraint("(contact_id IS NULL) <> (lead_id IS NULL)", name="one_recipient"),
        CheckConstraint(f"status IN {mr.MEMBER_STATUSES}", name="status_allowed"),
        CheckConstraint(f"added_via IN {mr.MEMBER_ADDED_VIA}", name="added_via_allowed"),
        CheckConstraint(
            f"skip_reason IS NULL OR skip_reason IN {mr.SKIP_REASONS}", name="skip_reason_allowed"
        ),
        CheckConstraint(
            "(status = 'skipped') = (skip_reason IS NOT NULL)", name="skipped_has_reason"
        ),
        # A person is a member of a campaign once.
        Index(
            "uq_campaign_members_contact",
            "tenant_id",
            "campaign_id",
            "contact_id",
            unique=True,
            postgresql_where=text("contact_id IS NOT NULL"),
        ),
        Index(
            "uq_campaign_members_lead",
            "tenant_id",
            "campaign_id",
            "lead_id",
            unique=True,
            postgresql_where=text("lead_id IS NOT NULL"),
        ),
        Index(
            "ix_campaign_members_tenant_id_campaign_id_status", "tenant_id", "campaign_id", "status"
        ),
        Index(
            "ix_campaign_members_tenant_id_contact_id",
            "tenant_id",
            "contact_id",
            postgresql_where=text("contact_id IS NOT NULL"),
        ),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    added_via: Mapped[str] = mapped_column(String(20))
    skip_reason: Mapped[str | None] = mapped_column(String(30), default=None)


class MarketingMessage(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    """One message to one member on one channel, with the text that was actually made."""

    __tablename__ = "marketing_messages"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        # One message per member per channel.
        UniqueConstraint("tenant_id", "member_id", "channel"),
        ForeignKeyConstraint(
            ["tenant_id", "campaign_id", "member_id"],
            [
                "campaign_members.tenant_id",
                "campaign_members.campaign_id",
                "campaign_members.id",
            ],
            ondelete="RESTRICT",
        ),
        _fk("template_id", "email_templates"),
        CheckConstraint(CHANNEL_SHAPE, name="channel_shape"),
        CheckConstraint(f"status IN {mr.MESSAGE_STATUSES}", name="status_allowed"),
        CheckConstraint(
            f"(status IN {mr.SENT_STATUSES}) = (sent_at IS NOT NULL)", name="sent_has_time"
        ),
        CheckConstraint(
            f"error_code IS NULL OR status IN {mr.ERROR_STATUSES}", name="error_only_if_failed"
        ),
        CheckConstraint(
            "provider_message_id IS NULL OR provider IS NOT NULL", name="provider_id_needs_provider"
        ),
        CheckConstraint(f"to_address ~ '{mr.ADDRESS_PATTERN}'", name="address_shape"),
        CheckConstraint(
            f"btrim(subject) <> '' AND char_length(subject) <= {mr.MESSAGE_SUBJECT_MAX}",
            name="subject_valid",
        ),
        CheckConstraint(
            f"btrim(body) <> '' AND char_length(body) <= {mr.MESSAGE_BODY_MAX}", name="body_valid"
        ),
        Index(
            "uq_marketing_messages_provider_id",
            "tenant_id",
            "provider",
            "provider_message_id",
            unique=True,
            postgresql_where=text("provider_message_id IS NOT NULL"),
        ),
        Index(
            "ix_marketing_messages_tenant_id_campaign_id_status",
            "tenant_id",
            "campaign_id",
            "status",
        ),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    member_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    channel: Mapped[str] = mapped_column(String(30))
    template_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    to_address: Mapped[str] = mapped_column(String(320))
    subject: Mapped[str] = mapped_column(String(mr.MESSAGE_SUBJECT_MAX))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="queued", server_default="queued")
    provider: Mapped[str | None] = mapped_column(String(40), default=None)
    provider_message_id: Mapped[str | None] = mapped_column(String(200), default=None)
    error_code: Mapped[str | None] = mapped_column(String(60), default=None)
    scheduled_at: Mapped[datetime | None] = mapped_column(default=None)
    sent_at: Mapped[datetime | None] = mapped_column(default=None)
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))


class MarketingDeliveryEvent(UUIDPrimaryKeyMixin, TenantOwnedMixin, Base):
    """What happened to a message. Insert-only: nothing here is ever changed."""

    __tablename__ = "marketing_delivery_events"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        _fk("message_id", "marketing_messages"),
        CheckConstraint(CHANNEL_SHAPE, name="channel_shape"),
        CheckConstraint(f"event_type IN {mr.EVENT_TYPES}", name="event_type_allowed"),
        CheckConstraint(
            "provider_event_id IS NULL OR btrim(provider_event_id) <> ''",
            name="provider_event_id_not_blank",
        ),
        CheckConstraint("jsonb_typeof(detail) = 'object'", name="detail_is_object"),
        CheckConstraint(
            f"pg_column_size(detail) <= {mr.EVENT_DETAIL_MAX_BYTES}", name="detail_size"
        ),
        # A provider that repeats an event (webhooks are delivered more than once) is ignored.
        Index(
            "uq_marketing_delivery_events_provider_event",
            "tenant_id",
            "message_id",
            "provider_event_id",
            unique=True,
            postgresql_where=text("provider_event_id IS NOT NULL"),
        ),
        Index(
            "ix_marketing_delivery_events_tenant_id_message_id_occurred_at",
            "tenant_id",
            "message_id",
            "occurred_at",
        ),
    )

    message_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    channel: Mapped[str] = mapped_column(String(30))
    event_type: Mapped[str] = mapped_column(String(20))
    occurred_at: Mapped[datetime]
    received_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
    provider_event_id: Mapped[str | None] = mapped_column(String(200), default=None)
    detail: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
