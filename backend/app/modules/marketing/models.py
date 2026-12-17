"""Marketing campaigns (Sprint 1): one tenant table. Nothing is ever hard-deleted: a campaign is
archived instead (the application role has no DELETE privilege, see migration 0088)."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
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

from app.core.models import (
    Base,
    TenantOwnedMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    VersionedMixin,
)
from app.modules.marketing import rules, segment_rules


class Campaign(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, VersionedMixin, Base):
    __tablename__ = "campaigns"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"], ["users.tenant_id", "users.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "submitted_by"], ["users.tenant_id", "users.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "approved_by"], ["users.tenant_id", "users.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("(submitted_by IS NULL) = (submitted_at IS NULL)", name="submission_pair"),
        CheckConstraint("(approved_by IS NULL) = (approved_at IS NULL)", name="approval_pair"),
        CheckConstraint(
            "approved_by IS NULL OR submitted_by IS NOT NULL", name="approval_needs_submission"
        ),
        # Four eyes, enforced by the database too: nobody approves what they sent for approval.
        CheckConstraint(
            "approved_by IS NULL OR approved_by <> submitted_by", name="approver_not_submitter"
        ),
        CheckConstraint(
            "decision_note IS NULL OR char_length(decision_note) <= 1000",
            name="decision_note_length",
        ),
        # The audience: the database refuses another organisation's segment (composite key).
        ForeignKeyConstraint(
            ["tenant_id", "segment_id"], ["segments.tenant_id", "segments.id"], ondelete="RESTRICT"
        ),
        # The message text: the database refuses another organisation's template (composite key).
        ForeignKeyConstraint(
            ["tenant_id", "template_id"],
            ["email_templates.tenant_id", "email_templates.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "(message_subject IS NULL) = (message_body IS NULL)", name="message_copy_complete"
        ),
        CheckConstraint(f"char_length(name) BETWEEN 1 AND {rules.NAME_MAX}", name="name_length"),
        CheckConstraint(
            f"description IS NULL OR char_length(description) <= {rules.DESCRIPTION_MAX}",
            name="description_length",
        ),
        # Only the shape of a channel code is checked here, so a new channel needs no migration.
        CheckConstraint(f"channel ~ '{rules.CHANNEL_PATTERN}'", name="channel_shape"),
        CheckConstraint(
            "status IN ('draft','pending_approval','scheduled','active','paused',"
            "'completed','archived')",
            name="status_allowed",
        ),
        CheckConstraint(
            "start_date IS NULL OR end_date IS NULL OR end_date >= start_date",
            name="dates_in_order",
        ),
        CheckConstraint(
            "(status = 'archived') = (archived_at IS NOT NULL)", name="archived_at_matches_status"
        ),
        Index(
            "uq_campaigns_tenant_name_live",
            "tenant_id",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("status <> 'archived'"),
        ),
        Index("ix_campaigns_tenant_id_status", "tenant_id", "status"),
        Index(
            "ix_campaigns_tenant_id_segment_id",
            "tenant_id",
            "segment_id",
            postgresql_where=text("segment_id IS NOT NULL"),
        ),
        Index(
            "ix_campaigns_tenant_id_template_id",
            "tenant_id",
            "template_id",
            postgresql_where=text("template_id IS NOT NULL"),
        ),
        Index("ix_campaigns_tenant_id_created_at", "tenant_id", text("created_at DESC")),
    )

    name: Mapped[str] = mapped_column(String(rules.NAME_MAX))
    description: Mapped[str | None] = mapped_column(Text, default=None)
    channel: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    start_date: Mapped[date | None] = mapped_column(Date, default=None)
    end_date: Mapped[date | None] = mapped_column(Date, default=None)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid)
    archived_at: Mapped[datetime | None] = mapped_column(default=None)
    segment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    template_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    # The template's words as they were sent for approval; later template edits do not touch them.
    message_subject: Mapped[str | None] = mapped_column(String(200), default=None)
    message_body: Mapped[str | None] = mapped_column(Text, default=None)
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    submitted_at: Mapped[datetime | None] = mapped_column(default=None)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    approved_at: Mapped[datetime | None] = mapped_column(default=None)
    decision_note: Mapped[str | None] = mapped_column(Text, default=None)


class Segment(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, VersionedMixin, Base):
    """A saved audience: conditions over contacts (Marketing Sprint 2). Who can actually be written
    to (an address and a granted consent) is a rule of the counting query, not a stored condition.
    Archived, never deleted: later campaigns will point at it."""

    __tablename__ = "segments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "created_by"], ["users.tenant_id", "users.id"], ondelete="RESTRICT"
        ),
        CheckConstraint(
            f"char_length(name) BETWEEN 1 AND {segment_rules.NAME_MAX}", name="name_length"
        ),
        CheckConstraint(
            f"description IS NULL OR char_length(description) <= {rules.DESCRIPTION_MAX}",
            name="description_length",
        ),
        CheckConstraint("jsonb_typeof(conditions) = 'object'", name="conditions_object"),
        Index(
            "uq_segments_tenant_name_live",
            "tenant_id",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("archived_at IS NULL"),
        ),
        Index("ix_segments_tenant_id_created_at", "tenant_id", text("created_at DESC")),
    )

    name: Mapped[str] = mapped_column(String(segment_rules.NAME_MAX))
    description: Mapped[str | None] = mapped_column(Text, default=None)
    conditions: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid)
    archived_at: Mapped[datetime | None] = mapped_column(default=None)


class MarketingSettings(VersionedMixin, Base):
    """The organisation's marketing settings (Sprint 4): today only the postal address that every
    marketing e-mail carries in its footer. No row means no address yet, so nothing can be sent."""

    __tablename__ = "marketing_settings"
    __table_args__ = (
        CheckConstraint(
            "char_length(postal_address) BETWEEN 10 AND 500", name="postal_address_length"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "updated_by_user_id"],
            ["users.tenant_id", "users.id"],
            ondelete="RESTRICT",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="RESTRICT"), primary_key=True
    )
    postal_address: Mapped[str] = mapped_column(Text)
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
