"""A campaign can point at an e-mail template (Marketing MK4b).

Revision ID: 0094
Revises: 0093
Create Date: 2026-12-06

One new nullable column on `campaigns`. The link is a composite foreign key
(tenant_id, template_id) -> email_templates(tenant_id, id), so the database itself refuses a
campaign that points at another organisation's template. RESTRICT: a template a campaign uses can
never be deleted (templates are deactivated anyway). Row-level security is unchanged: the column is
part of the same tenant-owned row.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0094"
down_revision: str | None = "0093"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("campaigns", sa.Column("template_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_campaigns_tenant_id_template_id_email_templates"),
        "campaigns",
        "email_templates",
        ["tenant_id", "template_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_campaigns_tenant_id_template_id",
        "campaigns",
        ["tenant_id", "template_id"],
        postgresql_where=sa.text("template_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_campaigns_tenant_id_template_id", table_name="campaigns")
    op.drop_constraint(
        op.f("fk_campaigns_tenant_id_template_id_email_templates"), "campaigns", type_="foreignkey"
    )
    op.drop_column("campaigns", "template_id")
