"""Lead tables: ``leads``, ``lead_activities`` (timeline) and ``lead_assignments`` (history)."""

import uuid
from datetime import datetime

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
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import (
    Base,
    SoftDeleteMixin,
    TenantOwnedMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    VersionedMixin,
)
from app.modules.leads.company import INDUSTRIES, SIZES, WEBSITE_PATTERN

LEAD_STATUSES = ("new", "contacted", "qualified", "unqualified", "converted")
# Real-estate wishes (ADR 0013, step PC2). Budgets are whole rupees, so integers, never floats.
PROPERTY_TYPES = ("apartment", "villa", "plot", "commercial")
COMPANY_INDUSTRY_KEYS = tuple(INDUSTRIES)
# Activities a user records by hand ...
USER_ACTIVITY_KINDS = ("note", "call", "email", "meeting")
# ... and ones the system writes automatically when something happens to the lead.
SYSTEM_ACTIVITY_KINDS = ("created", "status_changed", "assigned", "converted")
ACTIVITY_KINDS = USER_ACTIVITY_KINDS + SYSTEM_ACTIVITY_KINDS


class Lead(
    UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, SoftDeleteMixin, VersionedMixin, Base
):
    """A potential customer. Conversion turns it into an account + contact (+ opportunity)."""

    __tablename__ = "leads"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "owner_id"], ["users.tenant_id", "users.id"], ondelete="RESTRICT"
        ),
        # The campaign that brought this lead in (Marketing foundation, ADR 0043).
        ForeignKeyConstraint(
            ["tenant_id", "source_campaign_id"],
            ["campaigns.tenant_id", "campaigns.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "converted_account_id"],
            ["accounts.tenant_id", "accounts.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "converted_contact_id"],
            ["contacts.tenant_id", "contacts.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "converted_opportunity_id"],
            ["opportunities.tenant_id", "opportunities.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(f"status IN {LEAD_STATUSES}", name="status_allowed"),
        # "converted" and the conversion timestamp always go together.
        CheckConstraint(
            "(status = 'converted') = (converted_at IS NOT NULL)", name="converted_consistent"
        ),
        # A converted lead always points at the account and contact it became.
        CheckConstraint(
            "status <> 'converted' OR "
            "(converted_account_id IS NOT NULL AND converted_contact_id IS NOT NULL)",
            name="converted_has_records",
        ),
        CheckConstraint(
            f"property_type IS NULL OR property_type IN {PROPERTY_TYPES}",
            name="property_type_allowed",
        ),
        CheckConstraint(
            "(budget_min_inr IS NULL OR budget_min_inr >= 0) "
            "AND (budget_max_inr IS NULL OR budget_max_inr >= 0)",
            name="budget_not_negative",
        ),
        CheckConstraint(
            "budget_min_inr IS NULL OR budget_max_inr IS NULL OR budget_min_inr <= budget_max_inr",
            name="budget_in_order",
        ),
        # BP-02 / ADR 0026: only https://<host>, a known industry and a known size band.
        CheckConstraint(
            f"company_website IS NULL OR company_website ~ '{WEBSITE_PATTERN}'",
            name="company_website_shape",
        ),
        CheckConstraint(
            f"company_industry IS NULL OR company_industry IN {COMPANY_INDUSTRY_KEYS}",
            name="company_industry_allowed",
        ),
        CheckConstraint(
            f"company_size IS NULL OR company_size IN {SIZES}",
            name="company_size_allowed",
        ),
        # ADR 0027: the language the advisor should call in.
        CheckConstraint(
            "preferred_language IS NULL OR preferred_language IN ('en', 'hi', 'te')",
            name="preferred_language_allowed",
        ),
        # ADR 0036 (FM1): the same consent answer contacts have; dated whenever it changes.
        CheckConstraint(
            "email_consent IN ('unknown', 'granted', 'withdrawn')", name="email_consent_allowed"
        ),
        CheckConstraint(
            "(email_consent = 'unknown') = (email_consent_at IS NULL)", name="consent_dated"
        ),
        Index("ix_leads_tenant_id_status", "tenant_id", "status"),
        Index(
            "ix_leads_tenant_id_source_campaign_id",
            "tenant_id",
            "source_campaign_id",
            postgresql_where=text("source_campaign_id IS NOT NULL"),
        ),
        Index("ix_leads_tenant_id_owner_id", "tenant_id", "owner_id"),
        Index("ix_leads_tenant_id_lower_email", "tenant_id", func.lower(text("email"))),
        Index("ix_leads_tenant_id_created_at", "tenant_id", "created_at"),
    )

    first_name: Mapped[str | None] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    company_name: Mapped[str | None] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(50))
    job_title: Mapped[str | None] = mapped_column(String(150))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'new'"))
    source: Mapped[str | None] = mapped_column(String(50))
    source_campaign_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    converted_at: Mapped[datetime | None] = mapped_column(default=None)
    converted_account_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    converted_contact_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    converted_opportunity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    property_type: Mapped[str | None] = mapped_column(String(20))
    budget_min_inr: Mapped[int | None] = mapped_column(BigInteger)
    budget_max_inr: Mapped[int | None] = mapped_column(BigInteger)
    location: Mapped[str | None] = mapped_column(String(160))
    company_website: Mapped[str | None] = mapped_column(String(255))
    company_industry: Mapped[str | None] = mapped_column(String(40))
    company_size: Mapped[str | None] = mapped_column(String(10))
    preferred_language: Mapped[str | None] = mapped_column(String(2))
    email_consent: Mapped[str] = mapped_column(String(20), server_default=text("'unknown'"))
    email_consent_at: Mapped[datetime | None] = mapped_column(default=None)


class LeadActivity(UUIDPrimaryKeyMixin, TenantOwnedMixin, Base):
    """One entry on a lead's timeline (a call, a note, a status change, ...)."""

    __tablename__ = "lead_activities"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "lead_id"], ["leads.tenant_id", "leads.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "actor_user_id"], ["users.tenant_id", "users.id"], ondelete="RESTRICT"
        ),
        CheckConstraint(f"kind IN {ACTIVITY_KINDS}", name="kind_allowed"),
        Index(
            "ix_lead_activities_tenant_id_lead_id_occurred_at",
            "tenant_id",
            "lead_id",
            "occurred_at",
        ),
    )

    lead_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(20))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(Text)
    # clock_timestamp(): the real insert time. (now() would be the transaction start, giving
    # several events of one request the same time.)
    occurred_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
    # Ever-increasing number: a stable tie-breaker so the timeline order is always exact.
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class LeadAssignment(UUIDPrimaryKeyMixin, TenantOwnedMixin, Base):
    """History of who owned a lead, who changed it and why. Rows are only ever added."""

    __tablename__ = "lead_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "lead_id"], ["leads.tenant_id", "leads.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "from_user_id"], ["users.tenant_id", "users.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "to_user_id"], ["users.tenant_id", "users.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "assigned_by_user_id"],
            ["users.tenant_id", "users.id"],
            ondelete="RESTRICT",
        ),
        Index(
            "ix_lead_assignments_tenant_id_lead_id_assigned_at",
            "tenant_id",
            "lead_id",
            "assigned_at",
        ),
    )

    lead_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    from_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    to_user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    assigned_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    reason: Mapped[str | None] = mapped_column(String(500))
    assigned_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
