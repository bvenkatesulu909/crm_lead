"""Marketing campaigns (Marketing Sprint 1).

Revision ID: 0088
Revises: 0087
Create Date: 2026-11-30

One new tenant table. ENABLE + FORCE row-level security and the tenant policy (ADR 0009). The
channel column only checks the *shape* of a code, so new channels need no migration. A campaign is
never deleted: the application role loses its DELETE privilege, "delete" means archive.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0088"
down_revision: str | None = "0087"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "campaigns",
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("channel", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="draft", nullable=False),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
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
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 120", name=op.f("ck_campaigns_name_length")
        ),
        sa.CheckConstraint(
            "description IS NULL OR char_length(description) <= 2000",
            name=op.f("ck_campaigns_description_length"),
        ),
        sa.CheckConstraint("channel ~ '^[a-z_]{2,30}$'", name=op.f("ck_campaigns_channel_shape")),
        sa.CheckConstraint(
            "status IN ('draft','scheduled','active','paused','completed','archived')",
            name=op.f("ck_campaigns_status_allowed"),
        ),
        sa.CheckConstraint(
            "start_date IS NULL OR end_date IS NULL OR end_date >= start_date",
            name=op.f("ck_campaigns_dates_in_order"),
        ),
        sa.CheckConstraint(
            "(status = 'archived') = (archived_at IS NOT NULL)",
            name=op.f("ck_campaigns_archived_at_matches_status"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["users.tenant_id", "users.id"],
            name=op.f("fk_campaigns_tenant_id_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_campaigns_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_campaigns")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_campaigns_tenant_id_id")),
    )
    op.create_index(
        "uq_campaigns_tenant_name_live",
        "campaigns",
        ["tenant_id", sa.text("lower(name)")],
        unique=True,
        postgresql_where=sa.text("status <> 'archived'"),
    )
    op.create_index("ix_campaigns_tenant_id_status", "campaigns", ["tenant_id", "status"])
    op.create_index(
        "ix_campaigns_tenant_id_created_at",
        "campaigns",
        ["tenant_id", sa.text("created_at DESC")],
    )
    op.execute("ALTER TABLE campaigns ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE campaigns FORCE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY campaigns_tenant_isolation ON campaigns
            USING (tenant_id = crm_current_tenant())
            WITH CHECK (tenant_id = crm_current_tenant());
        """
    )
    # Campaigns are archived, never deleted: no role except the table owner may DELETE or TRUNCATE.
    op.execute(
        """
        DO $$
        DECLARE grantee_name text;
        BEGIN
          FOR grantee_name IN
            SELECT DISTINCT grantee FROM information_schema.role_table_grants
            WHERE table_schema = current_schema() AND table_name = 'campaigns'
              AND privilege_type IN ('DELETE', 'TRUNCATE')
              AND grantee <> current_user
          LOOP
            EXECUTE format('REVOKE DELETE, TRUNCATE ON campaigns FROM %I', grantee_name);
          END LOOP;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("campaigns")
