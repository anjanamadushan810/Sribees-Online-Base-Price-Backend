"""Damaged goods at receiving (owner 2026-11-29, docs/plans/damaged-at-receiving.md): part of a
delivery arrives damaged. Staff set that quantity aside WITHOUT QR labels and photograph it;
it never reaches the shop or SRIBEES Online. The owner or a manager decides later: the
supplier sends new goods for it (replacement), or it is a loss (write-off).

- receipt_draft_lines.damaged / receipt_lines.damaged: the part came damaged. Its batch is
  'quarantine' (labels, picks, transfers and corrections already refuse such a batch).
- damage_photos: photos taken at receiving (on the draft line, then on the receipt line)
- damaged_goods: one row per damaged receipt line -- the decision and, for a replacement,
  the new batch that came for it (sent to Online once, keyed by the receipt line id)
- stock move 'replace_out' / 'replace_in': damaged units leave and the supplier's new ones
  come in at the same value (1300 -> 1300, no journal; the bill was paid in full)

Revision ID: 0031
Revises: 0030
"""

from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None

OLD = ("'grn','supplier_return','transfer_out','transfer_in','writeoff','count','dispatch',"
       "'undispatch','return','opening','revalue','repack_out','repack_in','use',"
       "'correct_out','correct_in'")
NEW = OLD + ",'replace_out','replace_in'"


def upgrade() -> None:
    op.execute("ALTER TABLE receipt_lines ADD COLUMN damaged boolean NOT NULL DEFAULT false")
    op.execute("ALTER TABLE receipt_draft_lines ADD COLUMN damaged boolean NOT NULL "
               "DEFAULT false")
    op.execute("ALTER TABLE receipt_draft_lines ALTER COLUMN expiry_date DROP NOT NULL")
    op.execute("""
        ALTER TABLE receipt_draft_lines ADD CONSTRAINT receipt_draft_lines_expiry
            CHECK (expiry_date IS NOT NULL OR damaged)""")
    op.execute("""
        CREATE TABLE damage_photos (
            photo_id        uuid PRIMARY KEY,
            draft_id        uuid NOT NULL REFERENCES receipt_drafts (draft_id),
            draft_line_id   uuid REFERENCES receipt_draft_lines (draft_line_id)
                                ON DELETE CASCADE,
            receipt_line_id uuid REFERENCES receipt_lines (receipt_line_id),
            content_type    varchar(20) NOT NULL,
            data            bytea NOT NULL,
            uploaded_by     uuid REFERENCES users (user_id),
            uploaded_at     timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE INDEX damage_photos_draft_line ON damage_photos (draft_line_id)")
    op.execute("CREATE INDEX damage_photos_receipt_line ON damage_photos (receipt_line_id)")
    op.execute("""
        CREATE TABLE damaged_goods (
            receipt_line_id     uuid PRIMARY KEY REFERENCES receipt_lines (receipt_line_id),
            batch_id            uuid NOT NULL REFERENCES stock_batches (batch_id),
            branch_id           uuid NOT NULL REFERENCES branches (branch_id),
            supplier_id         uuid NOT NULL REFERENCES suppliers (supplier_id),
            units               integer NOT NULL CHECK (units > 0),
            decision            varchar(10) CHECK (decision IN ('replace', 'loss')),
            decided_by          uuid REFERENCES users (user_id),
            decided_at          timestamptz,
            note                varchar(500),
            adjustment_id       uuid REFERENCES stock_adjustments (adjustment_id),
            replacement_batch_id uuid REFERENCES stock_batches (batch_id),
            replaced_by         uuid REFERENCES users (user_id),
            replaced_at         timestamptz,
            send_status         varchar(10) NOT NULL DEFAULT 'off'
                CHECK (send_status IN ('off', 'pending', 'sent', 'refused')),
            send_reason         varchar(300),
            send_attempts       integer NOT NULL DEFAULT 0,
            created_at          timestamptz NOT NULL DEFAULT now(),
            CHECK (decision IS NOT NULL OR (decided_at IS NULL AND adjustment_id IS NULL
                                            AND replacement_batch_id IS NULL)),
            CHECK (replacement_batch_id IS NULL OR decision = 'replace'),
            CHECK (adjustment_id IS NULL OR decision = 'loss')
        )""")
    op.execute("CREATE INDEX damaged_goods_open ON damaged_goods (branch_id) "
               "WHERE replacement_batch_id IS NULL")
    op.execute("CREATE INDEX damaged_goods_pending ON damaged_goods (send_status) "
               "WHERE send_status = 'pending'")
    op.execute("ALTER TABLE stock_moves DROP CONSTRAINT stock_moves_move_type_check")
    op.execute(f"ALTER TABLE stock_moves ADD CONSTRAINT stock_moves_move_type_check "
               f"CHECK (move_type IN ({NEW}))")


def downgrade() -> None:
    op.execute("ALTER TABLE stock_moves DROP CONSTRAINT stock_moves_move_type_check")
    op.execute(f"ALTER TABLE stock_moves ADD CONSTRAINT stock_moves_move_type_check "
               f"CHECK (move_type IN ({OLD}))")
    op.execute("DROP TABLE damaged_goods")
    op.execute("DROP TABLE damage_photos")
    op.execute("ALTER TABLE receipt_draft_lines DROP CONSTRAINT receipt_draft_lines_expiry")
    op.execute("ALTER TABLE receipt_draft_lines ALTER COLUMN expiry_date SET NOT NULL")
    op.execute("ALTER TABLE receipt_draft_lines DROP COLUMN damaged")
    op.execute("ALTER TABLE receipt_lines DROP COLUMN damaged")
