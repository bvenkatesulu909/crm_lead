"""Marketing foundation: members, messages, delivery events, a consent ledger, lead attribution.

Revision ID: 0091
Revises: 0090
Create Date: 2026-12-02

ADR 0043. Four new tenant tables and one new nullable column (`leads.source_campaign_id`). Every
table has ENABLE + FORCE row-level security and the tenant policy (ADR 0009) and composite
(tenant_id, other_id) foreign keys. The application role cannot DELETE members, messages or
consents; delivery events and consents are insert-only (a trigger refuses UPDATE; events may be
deleted only after 365 days, consents never). Existing contacts with a granted or withdrawn e-mail
answer get one starting ledger row each. `channel` is only a shape check, so new channels need no
migration. Nothing is sent and no provider is involved.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0091"
down_revision: str | None = "0090"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHANNEL = "channel ~ '^[a-z_]{2,30}$'"
ADDRESS = "to_address ~ '^[^@\\s]+@[^@\\s]+$'"


def _base_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
    ]


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def _tenant_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id"],
        ["tenants.id"],
        name=op.f(f"fk_{table}_tenant_id_tenants"),
        ondelete="RESTRICT",
    )


def _fk(table: str, column: str, other: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", column],
        [f"{other}.tenant_id", f"{other}.id"],
        name=op.f(f"fk_{table}_tenant_id_{column}_{other}"),
        ondelete="RESTRICT",
    )


def _rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
    op.execute(
        f"""
        CREATE POLICY {table}_tenant_isolation ON {table}
            USING (tenant_id = crm_current_tenant())
            WITH CHECK (tenant_id = crm_current_tenant());
        """
    )


def _revoke(table: str, privileges: str) -> None:
    """Take these privileges away from every role except the table's owner."""
    types = ", ".join(f"'{p.strip()}'" for p in privileges.split(","))
    # The table and privilege names are constants written in this file, never user input.
    op.execute(
        f"""
        DO $$
        DECLARE grantee_name text;
        BEGIN
          FOR grantee_name IN
            SELECT DISTINCT grantee FROM information_schema.role_table_grants
            WHERE table_schema = current_schema() AND table_name = '{table}'
              AND privilege_type IN ({types})
              AND grantee <> current_user
          LOOP
            EXECUTE format('REVOKE {privileges} ON {table} FROM %I', grantee_name);
          END LOOP;
        END $$;
        """  # noqa: S608
    )


def upgrade() -> None:
    # --- campaign_members ---------------------------------------------------------------------
    op.create_table(
        "campaign_members",
        *_base_columns(),
        sa.Column("campaign_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("lead_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("added_via", sa.String(length=20), nullable=False),
        sa.Column("skip_reason", sa.String(length=30), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "(contact_id IS NULL) <> (lead_id IS NULL)",
            name=op.f("ck_campaign_members_one_recipient"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'failed', 'skipped', 'removed')",
            name=op.f("ck_campaign_members_status_allowed"),
        ),
        sa.CheckConstraint(
            "added_via IN ('segment', 'manual', 'lead_capture')",
            name=op.f("ck_campaign_members_added_via_allowed"),
        ),
        sa.CheckConstraint(
            "skip_reason IS NULL OR skip_reason IN "
            "('no_email', 'consent_unknown', 'consent_withdrawn', 'bounced')",
            name=op.f("ck_campaign_members_skip_reason_allowed"),
        ),
        sa.CheckConstraint(
            "(status = 'skipped') = (skip_reason IS NOT NULL)",
            name=op.f("ck_campaign_members_skipped_has_reason"),
        ),
        _fk("campaign_members", "campaign_id", "campaigns"),
        _fk("campaign_members", "contact_id", "contacts"),
        _fk("campaign_members", "lead_id", "leads"),
        _tenant_fk("campaign_members"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_campaign_members")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_campaign_members_tenant_id_id")),
        sa.UniqueConstraint(
            "tenant_id",
            "campaign_id",
            "id",
            name=op.f("uq_campaign_members_tenant_id_campaign_id_id"),
        ),
    )
    op.create_index(
        "uq_campaign_members_contact",
        "campaign_members",
        ["tenant_id", "campaign_id", "contact_id"],
        unique=True,
        postgresql_where=sa.text("contact_id IS NOT NULL"),
    )
    op.create_index(
        "uq_campaign_members_lead",
        "campaign_members",
        ["tenant_id", "campaign_id", "lead_id"],
        unique=True,
        postgresql_where=sa.text("lead_id IS NOT NULL"),
    )
    op.create_index(
        "ix_campaign_members_tenant_id_campaign_id_status",
        "campaign_members",
        ["tenant_id", "campaign_id", "status"],
    )
    op.create_index(
        "ix_campaign_members_tenant_id_contact_id",
        "campaign_members",
        ["tenant_id", "contact_id"],
        postgresql_where=sa.text("contact_id IS NOT NULL"),
    )
    _rls("campaign_members")
    _revoke("campaign_members", "DELETE, TRUNCATE")

    # --- marketing_messages -------------------------------------------------------------------
    op.create_table(
        "marketing_messages",
        *_base_columns(),
        sa.Column("campaign_id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.String(length=30), nullable=False),
        sa.Column("template_id", sa.Uuid(), nullable=True),
        sa.Column("to_address", sa.String(length=320), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="queued", nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=True),
        sa.Column("provider_message_id", sa.String(length=200), nullable=True),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(CHANNEL, name=op.f("ck_marketing_messages_channel_shape")),
        sa.CheckConstraint(
            "status IN ('queued', 'sending', 'sent', 'delivered', 'bounced', 'failed', "
            "'suppressed')",
            name=op.f("ck_marketing_messages_status_allowed"),
        ),
        sa.CheckConstraint(
            "(status IN ('sent', 'delivered', 'bounced')) = (sent_at IS NOT NULL)",
            name=op.f("ck_marketing_messages_sent_has_time"),
        ),
        sa.CheckConstraint(
            "error_code IS NULL OR status IN ('failed', 'bounced', 'suppressed')",
            name=op.f("ck_marketing_messages_error_only_if_failed"),
        ),
        sa.CheckConstraint(
            "provider_message_id IS NULL OR provider IS NOT NULL",
            name=op.f("ck_marketing_messages_provider_id_needs_provider"),
        ),
        sa.CheckConstraint(ADDRESS, name=op.f("ck_marketing_messages_address_shape")),
        sa.CheckConstraint(
            "btrim(subject) <> '' AND char_length(subject) <= 200",
            name=op.f("ck_marketing_messages_subject_valid"),
        ),
        sa.CheckConstraint(
            "btrim(body) <> '' AND char_length(body) <= 50000",
            name=op.f("ck_marketing_messages_body_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "campaign_id", "member_id"],
            [
                "campaign_members.tenant_id",
                "campaign_members.campaign_id",
                "campaign_members.id",
            ],
            name=op.f("fk_marketing_messages_tenant_id_campaign_id_member_id_campaign_members"),
            ondelete="RESTRICT",
        ),
        _fk("marketing_messages", "template_id", "email_templates"),
        _tenant_fk("marketing_messages"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_marketing_messages")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_marketing_messages_tenant_id_id")),
        sa.UniqueConstraint(
            "tenant_id",
            "member_id",
            "channel",
            name=op.f("uq_marketing_messages_tenant_id_member_id_channel"),
        ),
    )
    op.create_index(
        "uq_marketing_messages_provider_id",
        "marketing_messages",
        ["tenant_id", "provider", "provider_message_id"],
        unique=True,
        postgresql_where=sa.text("provider_message_id IS NOT NULL"),
    )
    op.create_index(
        "ix_marketing_messages_tenant_id_campaign_id_status",
        "marketing_messages",
        ["tenant_id", "campaign_id", "status"],
    )
    _rls("marketing_messages")
    _revoke("marketing_messages", "DELETE, TRUNCATE")

    # --- marketing_delivery_events (insert-only) ----------------------------------------------
    op.create_table(
        "marketing_delivery_events",
        *_base_columns(),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.String(length=30), nullable=False),
        sa.Column("event_type", sa.String(length=20), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("provider_event_id", sa.String(length=200), nullable=True),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.CheckConstraint(CHANNEL, name=op.f("ck_marketing_delivery_events_channel_shape")),
        sa.CheckConstraint(
            "event_type IN ('queued', 'sent', 'delivered', 'bounced', 'complained', "
            "'unsubscribed', 'failed')",
            name=op.f("ck_marketing_delivery_events_event_type_allowed"),
        ),
        sa.CheckConstraint(
            "provider_event_id IS NULL OR btrim(provider_event_id) <> ''",
            name=op.f("ck_marketing_delivery_events_provider_event_id_not_blank"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(detail) = 'object'",
            name=op.f("ck_marketing_delivery_events_detail_is_object"),
        ),
        sa.CheckConstraint(
            "pg_column_size(detail) <= 4096", name=op.f("ck_marketing_delivery_events_detail_size")
        ),
        _fk("marketing_delivery_events", "message_id", "marketing_messages"),
        _tenant_fk("marketing_delivery_events"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_marketing_delivery_events")),
        sa.UniqueConstraint(
            "tenant_id", "id", name=op.f("uq_marketing_delivery_events_tenant_id_id")
        ),
    )
    op.create_index(
        "uq_marketing_delivery_events_provider_event",
        "marketing_delivery_events",
        ["tenant_id", "message_id", "provider_event_id"],
        unique=True,
        postgresql_where=sa.text("provider_event_id IS NOT NULL"),
    )
    op.create_index(
        "ix_marketing_delivery_events_tenant_id_message_id_occurred_at",
        "marketing_delivery_events",
        ["tenant_id", "message_id", "occurred_at"],
    )
    _rls("marketing_delivery_events")
    op.execute(
        """
        CREATE FUNCTION marketing_delivery_events_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'UPDATE' THEN
            RAISE EXCEPTION 'marketing_delivery_events rows cannot be changed';
          END IF;
          IF OLD.received_at > now() - interval '365 days' THEN
            RAISE EXCEPTION
              'marketing_delivery_events rows can be deleted only after 365 days';
          END IF;
          RETURN OLD;
        END
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER marketing_delivery_events_guard
            BEFORE UPDATE OR DELETE ON marketing_delivery_events
            FOR EACH ROW EXECUTE FUNCTION marketing_delivery_events_guard();
        """
    )
    _revoke("marketing_delivery_events", "UPDATE, TRUNCATE")

    # --- communication_consents (append-only ledger) ------------------------------------------
    op.create_table(
        "communication_consents",
        *_base_columns(),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("lead_id", sa.Uuid(), nullable=True),
        sa.Column("channel", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("source", sa.String(length=30), nullable=False),
        sa.Column("evidence", sa.String(length=200), nullable=True),
        sa.Column("recorded_by_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.CheckConstraint(
            "(contact_id IS NULL) <> (lead_id IS NULL)",
            name=op.f("ck_communication_consents_one_subject"),
        ),
        sa.CheckConstraint(CHANNEL, name=op.f("ck_communication_consents_channel_shape")),
        sa.CheckConstraint(
            "status IN ('granted', 'withdrawn')",
            name=op.f("ck_communication_consents_status_allowed"),
        ),
        sa.CheckConstraint(
            "source IN ('contact_form', 'import', 'website_chat', 'phone', 'email_reply', "
            "'unsubscribe_link', 'staff', 'migration')",
            name=op.f("ck_communication_consents_source_allowed"),
        ),
        sa.CheckConstraint(
            "evidence IS NULL OR (btrim(evidence) <> '' AND char_length(evidence) <= 200)",
            name=op.f("ck_communication_consents_evidence_valid"),
        ),
        _fk("communication_consents", "contact_id", "contacts"),
        _fk("communication_consents", "lead_id", "leads"),
        _fk("communication_consents", "recorded_by_user_id", "users"),
        _tenant_fk("communication_consents"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_communication_consents")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_communication_consents_tenant_id_id")),
    )
    op.create_index(
        "ix_communication_consents_tenant_id_contact_id_channel_seq",
        "communication_consents",
        ["tenant_id", "contact_id", "channel", sa.text("seq DESC")],
        postgresql_where=sa.text("contact_id IS NOT NULL"),
    )
    op.create_index(
        "ix_communication_consents_tenant_id_lead_id_channel_seq",
        "communication_consents",
        ["tenant_id", "lead_id", "channel", sa.text("seq DESC")],
        postgresql_where=sa.text("lead_id IS NOT NULL"),
    )
    _rls("communication_consents")
    # Starting rows: what the contacts already say about e-mail (unknown has no row).
    op.execute(
        """
        INSERT INTO communication_consents
            (tenant_id, contact_id, channel, status, source, recorded_at)
        SELECT tenant_id, id, 'email', email_consent, 'migration', email_consent_at
        FROM contacts
        WHERE email_consent IN ('granted', 'withdrawn')
        ORDER BY email_consent_at, id;
        """
    )
    op.execute(
        """
        CREATE FUNCTION communication_consents_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'communication_consents is an append-only ledger';
        END
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER communication_consents_guard
            BEFORE UPDATE OR DELETE ON communication_consents
            FOR EACH ROW EXECUTE FUNCTION communication_consents_guard();
        """
    )
    _revoke("communication_consents", "UPDATE, DELETE, TRUNCATE")

    # --- lead attribution ---------------------------------------------------------------------
    op.add_column("leads", sa.Column("source_campaign_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_leads_tenant_id_source_campaign_id_campaigns"),
        "leads",
        "campaigns",
        ["tenant_id", "source_campaign_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_leads_tenant_id_source_campaign_id",
        "leads",
        ["tenant_id", "source_campaign_id"],
        postgresql_where=sa.text("source_campaign_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_leads_tenant_id_source_campaign_id", table_name="leads")
    op.drop_constraint(
        op.f("fk_leads_tenant_id_source_campaign_id_campaigns"), "leads", type_="foreignkey"
    )
    op.drop_column("leads", "source_campaign_id")
    op.execute("DROP TRIGGER IF EXISTS communication_consents_guard ON communication_consents;")
    op.execute("DROP FUNCTION IF EXISTS communication_consents_guard();")
    op.drop_table("communication_consents")
    op.execute(
        "DROP TRIGGER IF EXISTS marketing_delivery_events_guard ON marketing_delivery_events;"
    )
    op.execute("DROP FUNCTION IF EXISTS marketing_delivery_events_guard();")
    op.drop_table("marketing_delivery_events")
    op.drop_table("marketing_messages")
    op.drop_table("campaign_members")
