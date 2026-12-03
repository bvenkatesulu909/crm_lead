"""E-mail suppression list (marketing consent and unsubscribe, MK1).

Revision ID: 0092
Revises: 0091
Create Date: 2026-12-03

ADR 0043. One tenant table, `email_suppressions`: addresses (kept only as a SHA-256) that never
receive marketing e-mail: unsubscribed, bounced, complained or added by hand. ENABLE + FORCE RLS
security and the tenant policy (ADR 0009). The application role cannot DELETE or TRUNCATE, and can
UPDATE only the three "lift" columns; a trigger allows exactly one change to a row: lifting it once.
At most one active entry per address and organisation.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0092"
down_revision: str | None = "0091"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _revoke(table: str, privileges: str) -> None:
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
    op.create_table(
        "email_suppressions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("address_hash", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.String(length=20), nullable=False),
        sa.Column("source", sa.String(length=30), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("lifted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lifted_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("lift_note", sa.String(length=200), nullable=True),
        sa.CheckConstraint(
            "address_hash ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_email_suppressions_address_hash_shape"),
        ),
        sa.CheckConstraint(
            "reason IN ('unsubscribed', 'bounced', 'complained', 'manual')",
            name=op.f("ck_email_suppressions_reason_allowed"),
        ),
        sa.CheckConstraint(
            "source ~ '^[a-z_]{2,30}$'", name=op.f("ck_email_suppressions_source_shape")
        ),
        sa.CheckConstraint(
            "(lifted_at IS NULL) = (lifted_by_user_id IS NULL)",
            name=op.f("ck_email_suppressions_lift_has_who"),
        ),
        sa.CheckConstraint(
            "lift_note IS NULL OR (btrim(lift_note) <> '' AND char_length(lift_note) <= 200)",
            name=op.f("ck_email_suppressions_lift_note_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_email_suppressions_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by_user_id"],
            ["users.tenant_id", "users.id"],
            name=op.f("fk_email_suppressions_tenant_id_created_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "lifted_by_user_id"],
            ["users.tenant_id", "users.id"],
            name=op.f("fk_email_suppressions_tenant_id_lifted_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_suppressions")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_email_suppressions_tenant_id_id")),
    )
    op.create_index(
        "uq_email_suppressions_tenant_id_address_hash_active",
        "email_suppressions",
        ["tenant_id", "address_hash"],
        unique=True,
        postgresql_where=sa.text("lifted_at IS NULL"),
    )
    op.execute("ALTER TABLE email_suppressions ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE email_suppressions FORCE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY email_suppressions_tenant_isolation ON email_suppressions
            USING (tenant_id = crm_current_tenant())
            WITH CHECK (tenant_id = crm_current_tenant());
        """
    )
    # Lock 1 (trigger): an entry is never deleted, and may change once: lifting it.
    op.execute(
        """
        CREATE FUNCTION email_suppressions_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'email_suppressions rows are never deleted';
          END IF;
          IF OLD.lifted_at IS NOT NULL
             OR NEW.lifted_at IS NULL
             OR NEW.id <> OLD.id OR NEW.tenant_id <> OLD.tenant_id
             OR NEW.address_hash <> OLD.address_hash OR NEW.reason <> OLD.reason
             OR NEW.source <> OLD.source
             OR NEW.created_by_user_id IS DISTINCT FROM OLD.created_by_user_id
             OR NEW.created_at <> OLD.created_at THEN
            RAISE EXCEPTION 'an e-mail suppression can only be lifted, once';
          END IF;
          RETURN NEW;
        END
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER email_suppressions_guard
            BEFORE UPDATE OR DELETE ON email_suppressions
            FOR EACH ROW EXECUTE FUNCTION email_suppressions_guard();
        """
    )
    # Lock 2: no table-wide UPDATE, no DELETE or TRUNCATE; only the three lift columns.
    _revoke("email_suppressions", "UPDATE, DELETE, TRUNCATE")
    op.execute(
        "GRANT UPDATE (lifted_at, lifted_by_user_id, lift_note) ON email_suppressions TO crm_app;"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS email_suppressions_guard ON email_suppressions;")
    op.execute("DROP FUNCTION IF EXISTS email_suppressions_guard();")
    op.drop_table("email_suppressions")
