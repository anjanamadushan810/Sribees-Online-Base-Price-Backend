"""A bill with a discount (owner 2026-11-30, docs/plans/bill-discount-2026-11-30.md): staff
enter the bill's printed prices and the invoice total really paid, and mark the bill as
discounted; the discount is spread over the lines at one rate. receipts.bill_discount keeps
how much that was (printed prices minus the invoice total); 0 for every other receipt.

Revision ID: 0032
Revises: 0031
"""

import sqlalchemy as sa

from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("receipts", sa.Column("bill_discount", sa.Numeric(14, 2), nullable=False,
                                        server_default="0"))
    op.create_check_constraint("ck_receipts_bill_discount", "receipts", "bill_discount >= 0")


def downgrade() -> None:
    op.drop_constraint("ck_receipts_bill_discount", "receipts", type_="check")
    op.drop_column("receipts", "bill_discount")
