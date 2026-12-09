"""A campaign keeps its own copy of the words sent for approval (MKT-305).

Revision ID: 0095
Revises: 0094
Create Date: 2026-12-08

Two nullable columns on `campaigns`, set together or not at all. Without the copy, editing a
template after approval would change what the approved campaign says. Row-level security is
unchanged: the columns are part of the same tenant-owned row.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0095"
down_revision: str | None = "0094"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("campaigns", sa.Column("message_subject", sa.String(200), nullable=True))
    op.add_column("campaigns", sa.Column("message_body", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_campaigns_message_copy_complete"),
        "campaigns",
        "(message_subject IS NULL) = (message_body IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_campaigns_message_copy_complete"), "campaigns", type_="check")
    op.drop_column("campaigns", "message_body")
    op.drop_column("campaigns", "message_subject")
