"""E-mail templates and the message history (ADR 0012, step CC1).

A message is one e-mail to (or, logged by hand, from) exactly one lead or one contact. The
recipient and the optional related record are real tenant-scoped foreign keys, one column per
kind of record, so the database itself refuses a message that points at another organisation's
data. Status flow (sending comes with step CC2):

    outbound:        queued ──worker──► sent
                        └──retries used up / address refused──► failed
    inbound_logged:  logged   (typed in by staff; nothing is sent)

Rows are never deleted: the migration takes DELETE away from the application role.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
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
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import (
    Base,
    TenantOwnedMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    VersionedMixin,
)
from app.modules.communications import consent_rules, unsubscribe_rules

DIRECTIONS = ("outbound", "inbound_logged")
MESSAGE_STATUSES = ("queued", "sent", "failed", "logged")
TEMPLATE_BODY_MAX = 20_000
MESSAGE_BODY_MAX = 50_000


def _fk(column: str, table: str) -> ForeignKeyConstraint:
    """A tenant-scoped reference: the other row must belong to the same organisation."""
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], ondelete="RESTRICT"
    )


class EmailTemplate(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, VersionedMixin, Base):
    """A reusable subject + body with placeholders such as ``{{recipient.first_name}}``."""

    __tablename__ = "email_templates"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "name"),
        _fk("created_by_user_id", "users"),
        _fk("updated_by_user_id", "users"),
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
        CheckConstraint("btrim(subject) <> ''", name="subject_not_blank"),
        CheckConstraint("btrim(body) <> ''", name="body_not_blank"),
        CheckConstraint(f"char_length(body) <= {TEMPLATE_BODY_MAX}", name="body_length"),
    )

    name: Mapped[str] = mapped_column(String(120))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class EmailMessage(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "email_messages"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        _fk("lead_id", "leads"),
        _fk("contact_id", "contacts"),
        _fk("account_id", "accounts"),
        _fk("opportunity_id", "opportunities"),
        _fk("template_id", "email_templates"),
        _fk("sent_by_user_id", "users"),
        CheckConstraint(f"direction IN {DIRECTIONS}", name="direction_allowed"),
        CheckConstraint(f"status IN {MESSAGE_STATUSES}", name="status_allowed"),
        CheckConstraint(
            "(direction = 'inbound_logged') = (status = 'logged')", name="logged_means_inbound"
        ),
        CheckConstraint("(lead_id IS NULL) <> (contact_id IS NULL)", name="one_recipient"),
        CheckConstraint("account_id IS NULL OR opportunity_id IS NULL", name="one_related_record"),
        CheckConstraint(
            "lead_id IS NULL OR (account_id IS NULL AND opportunity_id IS NULL)",
            name="lead_has_no_related_record",
        ),
        CheckConstraint("(status = 'sent') = (sent_at IS NOT NULL)", name="sent_has_time"),
        CheckConstraint("status = 'failed' OR error_code IS NULL", name="error_only_if_failed"),
        # A coarse shape check; the real address always comes from the lead or contact record.
        CheckConstraint("to_address ~ '^[^@\\s]+@[^@\\s]+$'", name="address_shape"),
        CheckConstraint("btrim(subject) <> ''", name="subject_not_blank"),
        CheckConstraint("btrim(body) <> ''", name="body_not_blank"),
        CheckConstraint(f"char_length(body) <= {MESSAGE_BODY_MAX}", name="body_length"),
        Index("ix_email_messages_tenant_id_lead_id", "tenant_id", "lead_id"),
        Index("ix_email_messages_tenant_id_contact_id", "tenant_id", "contact_id"),
        Index("ix_email_messages_tenant_id_account_id", "tenant_id", "account_id"),
        Index("ix_email_messages_tenant_id_opportunity_id", "tenant_id", "opportunity_id"),
        # The "own" list and the hourly sending limit both look up one sender's newest e-mails.
        Index(
            "ix_email_messages_tenant_id_sent_by_user_id_created_at",
            "tenant_id",
            "sent_by_user_id",
            "created_at",
        ),
        Index("ix_email_messages_tenant_id_created_at", "tenant_id", "created_at"),
        # Lists and histories are newest first by seq (migration 0039).
        Index("ix_email_messages_tenant_id_seq", "tenant_id", "seq"),
    )

    direction: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    lead_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    account_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    to_address: Mapped[str] = mapped_column(String(320))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    template_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    # Who wrote the e-mail, or who logged a received one.
    sent_by_user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    sent_at: Mapped[datetime | None] = mapped_column(default=None)
    # A short machine code when sending failed (e.g. "recipient_refused"), never the server's
    # full answer, which may contain personal data.
    error_code: Mapped[str | None] = mapped_column(String(60))
    # A database-assigned order: two e-mails stored in the same instant still sort reliably.
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))


class FollowUpPolicy(UUIDPrimaryKeyMixin, TenantOwnedMixin, Base):
    """An organisation's follow-up settings (ADR 0036). Insert-only: a change is a new row and the
    newest row (by ``seq``) is the one in force, so the history of who changed what is kept.
    The bounds repeat ``follow_up_rules.BOUNDS``; the database is the second wall."""

    __tablename__ = "follow_up_policies"
    __table_args__ = (
        _fk("created_by_user_id", "users"),
        _fk("template_id", "email_templates"),
        CheckConstraint("monthly_cap BETWEEN 1 AND 8", name="monthly_cap_bounds"),
        CheckConstraint("daily_cap BETWEEN 1 AND 100", name="daily_cap_bounds"),
        CheckConstraint("pending_cap BETWEEN 1 AND 20", name="pending_cap_bounds"),
        CheckConstraint("expiry_days BETWEEN 1 AND 30", name="expiry_days_bounds"),
        CheckConstraint("cooldown_days BETWEEN 1 AND 60", name="cooldown_days_bounds"),
        # Switching it on needs a template to fill in: a draft has to have words.
        CheckConstraint("NOT enabled OR template_id IS NOT NULL", name="enabled_has_template"),
        Index("ix_follow_up_policies_tenant_id_seq", "tenant_id", "seq"),
    )

    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    monthly_cap: Mapped[int] = mapped_column(server_default=text("3"))
    daily_cap: Mapped[int] = mapped_column(server_default=text("100"))
    pending_cap: Mapped[int] = mapped_column(server_default=text("20"))
    expiry_days: Mapped[int] = mapped_column(server_default=text("7"))
    cooldown_days: Mapped[int] = mapped_column(server_default=text("7"))
    template_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class CommunicationConsent(UUIDPrimaryKeyMixin, TenantOwnedMixin, Base):
    """One answer a person gave for one channel (ADR 0043). Append-only: the newest row for a
    person and channel is the current answer, and "unknown" is the absence of a row."""

    __tablename__ = "communication_consents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        _fk("contact_id", "contacts"),
        _fk("lead_id", "leads"),
        _fk("recorded_by_user_id", "users"),
        CheckConstraint("(contact_id IS NULL) <> (lead_id IS NULL)", name="one_subject"),
        CheckConstraint(f"channel ~ '{consent_rules.CHANNEL_PATTERN}'", name="channel_shape"),
        CheckConstraint(f"status IN {consent_rules.CONSENT_STATUSES}", name="status_allowed"),
        CheckConstraint(f"source IN {consent_rules.CONSENT_SOURCES}", name="source_allowed"),
        CheckConstraint(
            "evidence IS NULL OR (btrim(evidence) <> '' "
            f"AND char_length(evidence) <= {consent_rules.EVIDENCE_MAX})",
            name="evidence_valid",
        ),
        Index(
            "ix_communication_consents_tenant_id_contact_id_channel_seq",
            "tenant_id",
            "contact_id",
            "channel",
            text("seq DESC"),
            postgresql_where=text("contact_id IS NOT NULL"),
        ),
        Index(
            "ix_communication_consents_tenant_id_lead_id_channel_seq",
            "tenant_id",
            "lead_id",
            "channel",
            text("seq DESC"),
            postgresql_where=text("lead_id IS NOT NULL"),
        ),
    )

    contact_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    channel: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(30))
    evidence: Mapped[str | None] = mapped_column(String(consent_rules.EVIDENCE_MAX), default=None)
    recorded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    recorded_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))


class EmailSuppression(UUIDPrimaryKeyMixin, TenantOwnedMixin, Base):
    """An address that must never receive marketing e-mail (ADR 0043, MK1). Only the SHA-256 of
    the address is kept. Insert-only, except that an administrator may lift an entry once: the
    row then says when and by whom, and stays as history."""

    __tablename__ = "email_suppressions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        _fk("created_by_user_id", "users"),
        _fk("lifted_by_user_id", "users"),
        CheckConstraint("address_hash ~ '^[0-9a-f]{64}$'", name="address_hash_shape"),
        CheckConstraint(
            f"reason IN {unsubscribe_rules.SUPPRESSION_REASONS}", name="reason_allowed"
        ),
        CheckConstraint("source ~ '^[a-z_]{2,30}$'", name="source_shape"),
        CheckConstraint("(lifted_at IS NULL) = (lifted_by_user_id IS NULL)", name="lift_has_who"),
        CheckConstraint(
            "lift_note IS NULL OR (btrim(lift_note) <> '' AND char_length(lift_note) <= 200)",
            name="lift_note_valid",
        ),
        # One ACTIVE entry per address; a lifted one stays as history.
        Index(
            "uq_email_suppressions_tenant_id_address_hash_active",
            "tenant_id",
            "address_hash",
            unique=True,
            postgresql_where=text("lifted_at IS NULL"),
        ),
    )

    address_hash: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(30))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    lifted_at: Mapped[datetime | None] = mapped_column(default=None)
    lifted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    lift_note: Mapped[str | None] = mapped_column(String(200), default=None)
