"""The organisation's postal address for marketing e-mail (Marketing Sprint 4).

Revision ID: 0096
Revises: 0095
Create Date: 2026-12-15

One row per organisation, created the first time an administrator saves the address. A marketing
e-mail must carry the sender's postal address in its footer, so sending is refused without one
(sending_rules.with_footer). ENABLE + FORCE row-level security and the tenant policy (ADR 0009).
The row is never deleted: the application role has no DELETE privilege.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0096"
down_revision: str | None = "0095"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "marketing_settings",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("postal_address", sa.Text(), nullable=False),
        sa.Column("updated_by_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint(
            "char_length(postal_address) BETWEEN 10 AND 500",
            name=op.f("ck_marketing_settings_postal_address_length"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "updated_by_user_id"],
            ["users.tenant_id", "users.id"],
            name=op.f("fk_marketing_settings_tenant_id_updated_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_marketing_settings_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("tenant_id", name=op.f("pk_marketing_settings")),
    )
    op.execute("ALTER TABLE marketing_settings ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE marketing_settings FORCE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY marketing_settings_tenant_isolation ON marketing_settings
            USING (tenant_id = crm_current_tenant())
            WITH CHECK (tenant_id = crm_current_tenant());
        """
    )
    op.execute(
        """
        DO $$
        DECLARE grantee_name text;
        BEGIN
          FOR grantee_name IN
            SELECT DISTINCT grantee FROM information_schema.role_table_grants
            WHERE table_schema = current_schema() AND table_name = 'marketing_settings'
              AND privilege_type IN ('DELETE', 'TRUNCATE')
              AND grantee <> current_user
          LOOP
            EXECUTE format('REVOKE DELETE, TRUNCATE ON marketing_settings FROM %I', grantee_name);
          END LOOP;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("marketing_settings")
