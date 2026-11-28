"""Damaged goods at receiving (owner 2026-11-29, docs/plans/damaged-at-receiving.md).

Part of a delivery arrives damaged. Staff set that quantity aside WITHOUT QR labels and take
at least one photo (receipt drafts). Receiving puts it in a 'quarantine' batch: it is in
stock and in Finance at its cost (the bill is paid in full), but labels, picks, transfers
and corrections refuse it, and it is never sent to SRIBEES Online.

The owner or a manager then decides, per damaged line:

- replace: the supplier sends new goods for it. When they arrive, staff stick one QR label
  on each new unit: the damaged units leave (replace_out) and the new batch takes their
  value (replace_in) -- 1300 -> 1300, no journal, nothing more to pay. The new units go to
  Online once (keyed by the damaged receipt line id).
- loss: a write-off with reason 'damaged' through the usual approval (stock_control); the
  loss journal posts once approved. A rejected write-off lets them decide again.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.models import (
    Branch,
    DamagedGoods,
    DamagePhoto,
    OnlineProduct,
    OnlineVariant,
    Product,
    Receipt,
    ReceiptLine,
    StockAdjustment,
    StockBatch,
    Supplier,
    SupplyOrder,
)
from app.services import audit, labels, online_stock, stock, stock_control
from app.services.actors import Actor
from app.services.drafts import check_expiry, colombo_today
from app.services.errors import Conflict, Forbidden, NotFound, SupplyError

DECIDERS = ("owner", "purchasing", "branch_manager")  # owner: "owner or manager"
ROUND = 50


def state(dg: DamagedGoods, adj: StockAdjustment | None) -> str:
    """waiting (no decision) / replace_due / replaced / loss_pending / loss / loss_rejected."""
    if dg.decision is None:
        return "waiting"
    if dg.decision == "replace":
        return "replaced" if dg.replacement_batch_id else "replace_due"
    if adj is None or adj.status == "pending_approval":
        return "loss_pending"
    return "loss" if adj.status == "posted" else "loss_rejected"


async def _row(db: AsyncSession, receipt_line_id: uuid.UUID, scope: set[uuid.UUID] | None,
               *, lock: bool = False) -> DamagedGoods:
    dg = await db.get(DamagedGoods, receipt_line_id, with_for_update=lock,
                      populate_existing=lock)
    if dg is None or (scope is not None and dg.branch_id not in scope):
        raise NotFound("damaged goods not found")
    return dg


async def listing(db: AsyncSession, scope: set[uuid.UUID] | None, *,
                  open_only: bool = False) -> list[dict]:
    """Damaged goods, newest first, with their photos (ids) and where they stand."""
    q = (select(DamagedGoods, ReceiptLine, Receipt, Product, StockBatch, Supplier, Branch,
                SupplyOrder.order_no, StockAdjustment, OnlineProduct)
         .join(ReceiptLine, ReceiptLine.receipt_line_id == DamagedGoods.receipt_line_id)
         .join(Receipt, Receipt.receipt_id == ReceiptLine.receipt_id)
         .join(SupplyOrder, SupplyOrder.order_id == Receipt.order_id)
         .join(Product, Product.product_id == ReceiptLine.product_id)
         .join(StockBatch, StockBatch.batch_id == DamagedGoods.batch_id)
         .join(Supplier, Supplier.supplier_id == DamagedGoods.supplier_id)
         .join(Branch, Branch.branch_id == DamagedGoods.branch_id)
         .outerjoin(StockAdjustment,
                    StockAdjustment.adjustment_id == DamagedGoods.adjustment_id)
         .outerjoin(OnlineVariant, OnlineVariant.online_variant_id == ReceiptLine.product_id)
         .outerjoin(OnlineProduct,
                    OnlineProduct.online_product_id == OnlineVariant.online_product_id)
         .order_by(DamagedGoods.created_at.desc()).limit(500))
    if scope is not None:
        q = q.where(DamagedGoods.branch_id.in_(scope))
    rows = (await db.execute(q)).all()
    ids = [r[0].receipt_line_id for r in rows]
    photos: dict[uuid.UUID, list[uuid.UUID]] = {}
    if ids:
        for pid, lid in (await db.execute(
                select(DamagePhoto.photo_id, DamagePhoto.receipt_line_id)
                .where(DamagePhoto.receipt_line_id.in_(ids))
                .order_by(DamagePhoto.uploaded_at))).all():
            photos.setdefault(lid, []).append(pid)
    out = []
    for dg, line, receipt, product, batch, supplier, branch, order_no, adj, op in rows:
        st = state(dg, adj)
        if open_only and st in ("replaced", "loss"):
            continue
        out.append({
            "receipt_line_id": dg.receipt_line_id, "state": st, "decision": dg.decision,
            "name": product.name, "name_si": op.name_si if op else None,
            "image_url": op.image_url if op else None,
            "units": dg.units, "on_hand": int(batch.qty_on_hand),
            "unit_cost": batch.unit_cost, "value": batch.value_on_hand,
            "mrp": line.mrp, "batch_no": batch.batch_no, "receipt_no": receipt.receipt_no,
            "order_no": order_no, "received_date": receipt.received_date,
            "supplier_name": supplier.name, "branch_id": branch.branch_id,
            "branch_name": branch.name, "note": dg.note, "decided_at": dg.decided_at,
            "adjustment_no": adj.adjustment_no if adj else None,
            "replaced_at": dg.replaced_at, "online": dg.send_status,
            "online_reason": dg.send_reason, "photos": photos.get(dg.receipt_line_id, []),
            "days": (colombo_today() - receipt.received_date).days})
    return out


async def summary(db: AsyncSession, scope: set[uuid.UUID] | None) -> dict:
    rows = await listing(db, scope, open_only=True)
    return {"waiting": sum(1 for r in rows if r["state"] == "waiting"),
            "replace_due": sum(1 for r in rows if r["state"] == "replace_due"),
            "units": sum(r["on_hand"] for r in rows)}


async def decide(db: AsyncSession, actor: Actor, receipt_line_id: uuid.UUID, *,
                 decision: str, note: str | None, scope: set[uuid.UUID] | None) -> dict:
    if actor.role not in DECIDERS:
        raise Forbidden("the owner or a manager decides about damaged goods")
    if decision not in ("replace", "loss"):
        raise SupplyError("decide replace or loss")
    dg = await _row(db, receipt_line_id, scope, lock=True)
    adj = await db.get(StockAdjustment, dg.adjustment_id) if dg.adjustment_id else None
    st = state(dg, adj)
    if st not in ("waiting", "replace_due", "loss_rejected"):
        raise Conflict(f"already decided ({st.replace('_', ' ')})")
    note = (note or "").strip()[:500] or None
    batch = await db.get(StockBatch, dg.batch_id)
    dg.decision, dg.decided_by, dg.decided_at, dg.note = (
        decision, actor.user_id, datetime.now(UTC), note)
    dg.adjustment_id = None
    if decision == "loss":
        if batch.qty_on_hand <= 0:
            raise Conflict(f"batch {batch.batch_no} holds nothing any more")
        await db.flush()
        new = await stock_control.request_writeoff(
            db, actor, branch_id=dg.branch_id, reason="damaged",
            adjustment_date=colombo_today(),
            notes=f"damaged at receiving ({batch.batch_no})" + (f": {note}" if note else ""),
            lines=[stock_control.BatchQtyIn(batch_id=batch.batch_id, qty=batch.qty_on_hand)])
        dg.adjustment_id = new.adjustment_id
        adj = new
    await db.flush()
    await audit.record(db, user_id=actor.user_id, action=f"damaged.{decision}",
                       entity="stock_batch", entity_id=batch.batch_id,
                       after={"batch_no": batch.batch_no, "units": dg.units, "note": note,
                              "adjustment": adj.adjustment_no if decision == "loss" else None},
                       ip_address=actor.ip_address)
    return {"receipt_line_id": dg.receipt_line_id, "state": state(dg, adj)}


async def replace(db: AsyncSession, actor: Actor, receipt_line_id: uuid.UUID, *,
                  numbers: list[str], expiry_date: date | None, mfg_date: date | None,
                  scope: set[uuid.UUID] | None) -> dict:
    """The supplier's new goods came: one QR label per unit; the damaged ones leave."""
    dg = await _row(db, receipt_line_id, scope, lock=True)
    if dg.decision != "replace":
        raise Conflict("decide 'replace' first (owner or manager)")
    if dg.replacement_batch_id is not None:
        raise Conflict("the new goods for this were already taken in")
    damaged = await db.get(StockBatch, dg.batch_id, with_for_update=True,
                           populate_existing=True)
    units = int(damaged.qty_on_hand)
    if units <= 0:
        raise Conflict(f"batch {damaged.batch_no} holds nothing any more")
    product = await db.get(Product, damaged.product_id)
    line = await db.get(ReceiptLine, dg.receipt_line_id)
    receipt = await db.get(Receipt, line.receipt_id)
    today = colombo_today()
    check_expiry(expiry_date, today, mfg_date, product.name)
    parsed = [labels.parse_number(n) for n in numbers]
    if len(set(parsed)) != len(parsed):
        raise SupplyError(f"{product.name}: a QR label was scanned twice")
    if len(parsed) != units:
        raise SupplyError(f"{product.name}: {units} new units need {units} QR labels, "
                          f"{len(parsed)} scanned")
    from app.services.receiving import ReceiptLineIn, _labels_free_of_drafts  # noqa: PLC0415
    await _labels_free_of_drafts(
        db, [ReceiptLineIn(order_line_id=None, units=1, labels=tuple(parsed))], None)
    doc = dg.receipt_line_id
    out = await stock.move(db, batch=damaged, move_type="replace_out", qty=-damaged.qty_on_hand,
                           move_date=today, doc_type="replacement", doc_id=doc,
                           user_id=actor.user_id)
    new = await stock.create_batch(
        db, batch_no=f"{receipt.receipt_no}-R{line.line_no}", branch_id=damaged.branch_id,
        product=product, supplier_id=damaged.supplier_id, received_date=today,
        expiry_date=expiry_date, qty=out.qty * -1, value=-out.value)
    await stock.move(db, batch=new, move_type="replace_in", qty=-out.qty, value=-out.value,
                     move_date=today, doc_type="replacement", doc_id=doc, user_id=actor.user_id)
    await labels.link(db, actor, batch=new, numbers=parsed)
    dg.replacement_batch_id, dg.replaced_by, dg.replaced_at = (
        new.batch_id, actor.user_id, datetime.now(UTC))
    dg.send_status = "pending" if get_settings().online_stock_in else "off"
    await db.flush()
    await audit.record(db, user_id=actor.user_id, action="damaged.replaced",
                       entity="stock_batch", entity_id=new.batch_id,
                       after={"batch_no": new.batch_no, "from": damaged.batch_no,
                              "units": units, "value": str(-out.value)},
                       ip_address=actor.ip_address)
    return {"batch_id": new.batch_id, "batch_no": new.batch_no, "units": units,
            "online": dg.send_status}


async def photo(db: AsyncSession, photo_id: uuid.UUID,
                scope: set[uuid.UUID] | None) -> DamagePhoto:
    row = await db.get(DamagePhoto, photo_id)
    if row is None:
        raise NotFound("photo not found")
    branch = None
    if row.receipt_line_id is not None:
        dg = await db.get(DamagedGoods, row.receipt_line_id)
        branch = dg.branch_id if dg else None
    else:
        from app.models import ReceiptDraft  # noqa: PLC0415
        draft = await db.get(ReceiptDraft, row.draft_id)
        order = await db.get(SupplyOrder, draft.order_id) if draft else None
        branch = order.branch_id if order else None
    if scope is not None and branch not in scope:
        raise NotFound("photo not found")
    return row


# ---------------------------------------------------------------- Online (worker)
async def _send_one(db: AsyncSession, client: httpx.AsyncClient, key: uuid.UUID) -> str:
    dg = await db.get(DamagedGoods, key, with_for_update=True, populate_existing=True)
    if dg is None or dg.send_status != "pending" or dg.replacement_batch_id is None:
        return "skipped"
    line = await db.get(ReceiptLine, dg.receipt_line_id)
    receipt = await db.get(Receipt, line.receipt_id)
    branch = await db.get(Branch, dg.branch_id)
    batch = await db.get(StockBatch, dg.replacement_batch_id)
    variant = await db.get(OnlineVariant, line.product_id)
    dg.send_attempts += 1
    why = None
    if branch.online_branch_id is None:
        why = f"branch {branch.name} is not linked to a SRIBEESonline branch"
    elif variant is None:
        why = "this product is not an Online pack size"
    if why:
        dg.send_status, dg.send_reason = "refused", why[:300]
        return "refused"
    arrived = online_stock.Arrived(
        line_id=dg.receipt_line_id, online_product_id=variant.online_product_id,
        online_variant_id=variant.online_variant_id, units=int(batch.qty_received),
        free_units=0, value=batch.unit_cost * batch.qty_received,
        listed_price=line.listed_price, selling_price=line.selling_price,
        expiry_date=batch.expiry_date, mrp=line.mrp)
    try:
        (answer,) = await online_stock.send(client, branch.online_branch_id,
                                            f"{receipt.receipt_no}-R", [arrived])
    except SupplyError as exc:  # nothing known to be taken: try again next round
        dg.send_reason = str(exc)[:300]
        return "waiting"
    dg.send_status = "sent" if answer.sent else "refused"
    dg.send_reason = answer.reason
    return dg.send_status


async def run_once(sessionmaker: async_sessionmaker, client: httpx.AsyncClient) -> dict:
    if not online_stock.enabled():
        return {}
    async with sessionmaker() as db:
        keys = list(await db.scalars(
            select(DamagedGoods.receipt_line_id).where(DamagedGoods.send_status == "pending")
            .order_by(DamagedGoods.send_attempts, DamagedGoods.replaced_at).limit(ROUND)))
    totals: dict[str, int] = {}
    for key in keys:
        async with sessionmaker() as db, db.begin():
            status = await _send_one(db, client, key)
        totals[status] = totals.get(status, 0) + 1
    return totals


async def retry(db: AsyncSession, actor: Actor, receipt_line_id: uuid.UUID,
                scope: set[uuid.UUID] | None) -> None:
    await _row(db, receipt_line_id, scope)
    done = await db.execute(update(DamagedGoods).where(
        DamagedGoods.receipt_line_id == receipt_line_id, DamagedGoods.send_status == "refused")
        .values(send_status="pending", send_reason=None))
    if not done.rowcount:
        raise Conflict("this was not refused by Online")
    await audit.record(db, user_id=actor.user_id, action="damaged.send_retry",
                       entity="damaged_goods", entity_id=receipt_line_id, after={})
