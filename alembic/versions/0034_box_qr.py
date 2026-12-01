"""One QR per box (owner 2026-12-01): a label may cover several pieces of one batch.

- labels.units: pieces this QR covers (1 = the usual one-QR-per-piece label). Fixed once the
  label is on a batch.
- labels.units_out: pieces gone from it (sold, or counted missing). A box QR is 'used' when
  units_out reaches units. Per-piece labels: 0 while on the shelf, 1 once sold.
- receipt_draft_labels.units: the same while a delivery is being received in the staff app.
- receipt_draft_lines.box_size: pieces per box the staff typed (offered again next time).
- picks.from_box: a pick from a box QR; a box serves many orders, so the "a piece's label is on
  one order at a time" index skips those picks (the pieces left in the box are checked instead).
- adjustment_lines.label: a count made by scanning a box QR; when the adjustment posts, the
  box's units_out follows the counted difference.

Revision ID: 0034
Revises: 0033
"""

import sqlalchemy as sa

from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("labels", sa.Column("units", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("labels", sa.Column("units_out", sa.Integer(), nullable=False,
                                      server_default="0"))
    # per-piece labels already sold count as out
    op.execute("UPDATE labels SET units_out = 1 WHERE status = 'used'")
    op.create_check_constraint("ck_labels_units", "labels", "units >= 1")
    op.create_check_constraint("ck_labels_units_out", "labels",
                               "units_out >= 0 AND units_out <= units")
    op.add_column("receipt_draft_labels", sa.Column("units", sa.Integer(), nullable=False,
                                                    server_default="1"))
    op.create_check_constraint("ck_receipt_draft_labels_units", "receipt_draft_labels",
                               "units >= 1")
    op.add_column("receipt_draft_lines", sa.Column("box_size", sa.Integer()))
    op.create_check_constraint("ck_receipt_draft_lines_box_size", "receipt_draft_lines",
                               "box_size IS NULL OR box_size >= 2")
    op.add_column("adjustment_lines", sa.Column("label", sa.String(10),
                                                sa.ForeignKey("labels.number")))
    op.add_column("picks", sa.Column("from_box", sa.Boolean(), nullable=False,
                                     server_default=sa.false()))
    op.execute("DROP INDEX ux_picks_label_once")
    op.execute("CREATE UNIQUE INDEX ux_picks_label_once ON picks (label) "
               "WHERE NOT by_weight AND NOT from_box AND status IN ('picked', 'consumed')")
    op.execute(
        """
        CREATE FUNCTION sup_guard_label_units() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.status <> 'printed' AND NEW.units <> OLD.units THEN
                RAISE EXCEPTION 'label % already covers % pieces', OLD.number, OLD.units
                    USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER trg_labels_units_guard BEFORE UPDATE ON labels
            FOR EACH ROW EXECUTE FUNCTION sup_guard_label_units();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER trg_labels_units_guard ON labels; "
               "DROP FUNCTION sup_guard_label_units();")
    op.execute("DROP INDEX ux_picks_label_once")
    op.execute("CREATE UNIQUE INDEX ux_picks_label_once ON picks (label) "
               "WHERE NOT by_weight AND status IN ('picked', 'consumed')")
    op.drop_column("picks", "from_box")
    op.drop_column("adjustment_lines", "label")
    op.drop_constraint("ck_receipt_draft_lines_box_size", "receipt_draft_lines")
    op.drop_column("receipt_draft_lines", "box_size")
    op.drop_constraint("ck_receipt_draft_labels_units", "receipt_draft_labels")
    op.drop_column("receipt_draft_labels", "units")
    op.drop_constraint("ck_labels_units_out", "labels")
    op.drop_constraint("ck_labels_units", "labels")
    op.drop_column("labels", "units_out")
    op.drop_column("labels", "units")
