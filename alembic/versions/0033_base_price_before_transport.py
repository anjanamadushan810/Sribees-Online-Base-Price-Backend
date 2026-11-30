"""Two base prices (owner 2026-11-30): base_prices.unit_price stays the FINAL one (with the
line's transport share); pre_transport_price is the normal one, before transport. Both are
over paid + free units, after any bill discount. The same when a delivery has no transport.
Older rows keep it empty.

Revision ID: 0033
Revises: 0032
"""

import sqlalchemy as sa

from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("base_prices", sa.Column("pre_transport_price", sa.Numeric(12, 2)))


def downgrade() -> None:
    op.drop_column("base_prices", "pre_transport_price")
