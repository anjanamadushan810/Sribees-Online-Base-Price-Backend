"""Send every stock batch to SRIBEESonline's Super Admin branch report (owner, 2026-12-05).

The report shows each batch's expiry date, what Supply records on hand and its base price
(what one unit cost us). Online keeps a copy keyed by Supply's batch id
(``PUT /internal/supply/batch-report``), so sending again overwrites and nothing doubles.

Every batch goes, old ones too: nothing is posted again and no stock moves here. This reads
only. The worker sends all of a branch's batches every ``ONLINE_BATCH_REPORT_MINUTES``.

Base price: Supply's own record (``base_prices.unit_price``, the final one with the line's
transport share, over paid + free units after any bill discount). A receipt line's record
is the row written for its order line in the same transaction as the receipt, with the
value Supply's rule gives for that line. When one order line was received as several lines
in one receipt (split by expiry), the value tells them apart. No matching record: None
("Not recorded"). A batch made by repacking, or kept by weight, has no purchase line.
"""

from __future__ import annotations

import logging
import time
from decimal import ROUND_HALF_UP, Decimal

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.models import (
    BasePrice,
    Branch,
    OnlineVariant,
    Product,
    Receipt,
    ReceiptLine,
    StockBatch,
    StockRelease,
)
from app.services.errors import SupplyError

log = logging.getLogger("supply.batch_report")
CENT = Decimal("0.01")
CHUNK = 500
_next_round = 0.0


def enabled() -> bool:
    s = get_settings()
    return bool(s.online_batch_report_minutes > 0 and s.online_api_url
                and s.online_service_token)


def official_base_price(line: ReceiptLine) -> Decimal | None:
    """Supply's rule (receiving.receive): what the line cost, after any bill discount and
    with its transport share, over every unit that came, paid + free."""
    pieces = (line.units or 0) + (line.free_units or 0)
    if pieces <= 0:
        return None
    return ((line.line_value + (line.landed_cost or 0)) / pieces).quantize(CENT, ROUND_HALF_UP)


def _qty(v: Decimal) -> str:
    return format(Decimal(v).normalize(), "f")


async def rows(db: AsyncSession, branch: Branch) -> tuple[list[dict], list[str]]:
    """(batches to send, batch numbers that cannot be matched to an Online product)."""
    found = (await db.execute(
        select(StockBatch, ReceiptLine, Receipt, OnlineVariant, Product)
        .outerjoin(ReceiptLine, ReceiptLine.batch_id == StockBatch.batch_id)
        .outerjoin(Receipt, Receipt.receipt_id == ReceiptLine.receipt_id)
        .outerjoin(OnlineVariant, OnlineVariant.online_variant_id == StockBatch.product_id)
        .join(Product, Product.product_id == StockBatch.product_id)
        .where(StockBatch.branch_id == branch.branch_id)
        .order_by(StockBatch.received_date, StockBatch.batch_no))).all()
    # Supply's recorded base prices, per (order line, receipt time)
    order_lines = {ln.order_line_id for _, ln, *_ in found if ln is not None}
    recorded: dict[tuple, set[Decimal]] = {}
    if order_lines:
        for line_id, at, price in (await db.execute(
                select(BasePrice.line_id, BasePrice.recorded_at, BasePrice.unit_price)
                .where(BasePrice.line_id.in_(order_lines), BasePrice.voided_at.is_(None)))).all():
            recorded.setdefault((line_id, at), set()).add(price)
    released = dict((await db.execute(
        select(StockRelease.receipt_line_id, func.sum(StockRelease.units))
        .group_by(StockRelease.receipt_line_id))).all())

    out, unmatched = [], []
    for batch, line, receipt, variant, product in found:
        if variant is None:
            unmatched.append(batch.batch_no)
            continue
        price = None
        if line is not None and receipt is not None:
            rule = official_base_price(line)
            same_receipt = recorded.get((line.order_line_id, receipt.created_at), ())
            if rule is not None and rule in same_receipt:
                price = rule
        status = "available"
        if batch.status == "quarantine" or (line is not None and line.damaged):
            status = "damaged"
        elif line is not None and line.hold and (released.get(line.receipt_line_id) or 0) < (
                line.units + line.free_units):
            status = "held"
        out.append({
            "supply_batch_id": str(batch.batch_id),
            "product_id": str(variant.online_product_id),
            # a product sold without pack sizes has a default one carrying its own id
            "variant_id": (None if variant.online_variant_id == variant.online_product_id
                           else str(variant.online_variant_id)),
            "receipt_line_id": str(line.receipt_line_id) if line is not None else None,
            "batch_no": batch.batch_no, "receipt_no": receipt.receipt_no if receipt else None,
            "received_date": batch.received_date.isoformat() if batch.received_date else None,
            "expires_on": batch.expiry_date.isoformat() if batch.expiry_date else None,
            "quantity_received": _qty(batch.qty_received),
            "supply_remaining": _qty(max(batch.qty_on_hand, Decimal(0))),
            "unit": product.unit, "base_price": str(price) if price is not None else None,
            "status": status,
        })
    return out, unmatched


async def send_branch(db: AsyncSession, client: httpx.AsyncClient, branch: Branch) -> dict:
    s = get_settings()
    batches, unmatched = await rows(db, branch)
    stored, online_unmatched = 0, []
    for start in range(0, len(batches), CHUNK):
        try:
            r = await client.put(
                f"{s.online_api_url.rstrip('/')}/internal/supply/batch-report", timeout=60,
                headers={"Authorization": f"Bearer {s.online_service_token}"},
                json={"branch_id": str(branch.online_branch_id),
                      "batches": batches[start:start + CHUNK]})
        except httpx.HTTPError as exc:
            raise SupplyError(f"SRIBEESonline cannot be reached ({type(exc).__name__})") from None
        if r.status_code != 200:
            raise SupplyError(f"SRIBEESonline answered {r.status_code} for the batch report")
        body = r.json()
        stored += int(body.get("stored") or 0)
        online_unmatched += list(body.get("unmatched") or [])
    return {"batches": len(batches), "stored": stored, "with_expiry":
            sum(1 for b in batches if b["expires_on"]), "with_base_price":
            sum(1 for b in batches if b["base_price"]), "not_in_supply_catalogue": unmatched,
            "not_in_online": online_unmatched}


async def run_once(sessionmaker: async_sessionmaker, client: httpx.AsyncClient, *,
                   force: bool = False) -> dict | None:
    """Every branch linked to Online, every ONLINE_BATCH_REPORT_MINUTES. None = not due."""
    global _next_round
    if not enabled() and not force:
        return None
    if not force and time.monotonic() < _next_round:
        return None
    _next_round = time.monotonic() + get_settings().online_batch_report_minutes * 60
    async with sessionmaker() as db:
        branches = list(await db.scalars(select(Branch).where(
            Branch.online_branch_id.is_not(None)).order_by(Branch.name)))
        done = {}
        for b in branches:
            try:
                done[b.name] = await send_branch(db, client, b)
            except SupplyError as exc:
                done[b.name] = f"failed: {exc}"
    return done

