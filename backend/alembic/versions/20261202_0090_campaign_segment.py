"""A campaign can point at an audience segment (Marketing Sprint 2c).

Revision ID: 0090
Revises: 0089
Create Date: 2026-12-02

One new nullable column on `campaigns`. The link is a composite foreign key
(tenant_id, segment_id) -> segments(tenant_id, id), so the database itself refuses a campaign that
points at another organisation's segment. RESTRICT: a segment that a campaign uses can never be
deleted (segments are archived anyway). Row-level security is unchanged: the column is part of the
same tenant-owned row.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0090"
down_revision: str | None = "0089"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("campaigns", sa.Column("segment_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_campaigns_tenant_id_segment_id_segments"),
        "campaigns",
        "segments",
        ["tenant_id", "segment_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_campaigns_tenant_id_segment_id",
        "campaigns",
        ["tenant_id", "segment_id"],
        postgresql_where=sa.text("segment_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_campaigns_tenant_id_segment_id", table_name="campaigns")
    op.drop_constraint(
        op.f("fk_campaigns_tenant_id_segment_id_segments"), "campaigns", type_="foreignkey"
    )
    op.drop_column("campaigns", "segment_id")
