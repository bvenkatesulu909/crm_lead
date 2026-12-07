"""A campaign is sent for approval and approved by a different person (Marketing MK3).

Revision ID: 0093
Revises: 0092
Create Date: 2026-12-05

New status `pending_approval` and five nullable columns on `campaigns`: who sent it for approval and
when, who approved it and when, and the note of the last rejection. The database itself refuses a
campaign approved by the person who submitted it (four eyes), and keeps each person with their time.
Campaigns that already run keep working: no check demands an approval for the old states.
Row-level security is unchanged (same tenant-owned row).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0093"
down_revision: str | None = "0092"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = "status IN ('draft','scheduled','active','paused','completed','archived')"
NEW = "status IN ('draft','pending_approval','scheduled','active','paused','completed','archived')"


def upgrade() -> None:
    op.add_column("campaigns", sa.Column("submitted_by", sa.Uuid(), nullable=True))
    op.add_column("campaigns", sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("campaigns", sa.Column("approved_by", sa.Uuid(), nullable=True))
    op.add_column("campaigns", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("campaigns", sa.Column("decision_note", sa.Text(), nullable=True))
    for column in ("submitted_by", "approved_by"):
        op.create_foreign_key(
            op.f(f"fk_campaigns_tenant_id_{column}_users"),
            "campaigns",
            "users",
            ["tenant_id", column],
            ["tenant_id", "id"],
            ondelete="RESTRICT",
        )
    op.drop_constraint(op.f("ck_campaigns_status_allowed"), "campaigns", type_="check")
    op.create_check_constraint(op.f("ck_campaigns_status_allowed"), "campaigns", NEW)
    op.create_check_constraint(
        op.f("ck_campaigns_submission_pair"),
        "campaigns",
        "(submitted_by IS NULL) = (submitted_at IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_campaigns_approval_pair"),
        "campaigns",
        "(approved_by IS NULL) = (approved_at IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_campaigns_approval_needs_submission"),
        "campaigns",
        "approved_by IS NULL OR submitted_by IS NOT NULL",
    )
    op.create_check_constraint(
        op.f("ck_campaigns_approver_not_submitter"),
        "campaigns",
        "approved_by IS NULL OR approved_by <> submitted_by",
    )
    op.create_check_constraint(
        op.f("ck_campaigns_decision_note_length"),
        "campaigns",
        "decision_note IS NULL OR char_length(decision_note) <= 1000",
    )


def downgrade() -> None:
    # A campaign waiting for approval goes back to draft before the old status list returns.
    op.execute("UPDATE campaigns SET status = 'draft' WHERE status = 'pending_approval'")
    for name in (
        "decision_note_length",
        "approver_not_submitter",
        "approval_needs_submission",
        "approval_pair",
        "submission_pair",
    ):
        op.drop_constraint(op.f(f"ck_campaigns_{name}"), "campaigns", type_="check")
    op.drop_constraint(op.f("ck_campaigns_status_allowed"), "campaigns", type_="check")
    op.create_check_constraint(op.f("ck_campaigns_status_allowed"), "campaigns", OLD)
    for column in ("approved_by", "submitted_by"):
        op.drop_constraint(
            op.f(f"fk_campaigns_tenant_id_{column}_users"), "campaigns", type_="foreignkey"
        )
    for column in ("decision_note", "approved_at", "approved_by", "submitted_at", "submitted_by"):
        op.drop_column("campaigns", column)
