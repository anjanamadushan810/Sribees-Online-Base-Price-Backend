"""Batches for Online's Super Admin branch report (owner 2026-12-05): expiry, on hand and
Supply's own base price per batch; every batch, old ones too; reads only."""

import json
import uuid
from decimal import Decimal

import httpx
from sqlalchemy import func, select

from app.services import batch_report
from tests.stock_helpers import approved_order, fresh_supplier, new_product, receive
from tests.test_supplier_auth import settings_override

ON = {"online_api_url": "http://online.test", "online_service_token": "t" * 32,
      "online_batch_report_minutes": 15}


async def _branch(branch_id):
    from app.core.db import get_sessionmaker
    from app.models import Branch

    async with get_sessionmaker()() as s:
        return await s.get(Branch, uuid.UUID(str(branch_id)))


async def _rows(branch_id):
    from app.core.db import get_sessionmaker

    async with get_sessionmaker()() as s:
        return await batch_report.rows(s, await _branch(branch_id))


async def test_two_batches_with_their_own_expiry_and_base_price(client, owner, branch):
    """One product, two deliveries: each batch keeps its expiry and Supply's base price.
    Free units lower it, as Supply's rule does; the order price is never used."""
    supplier = await fresh_supplier(client, owner)
    soap = await new_product(client, owner, name="Soap BR")
    oid, (line,) = await approved_order(owner, supplier, branch, [(soap, 10, "100.00")])
    r = await receive(client, owner, oid, [{"order_line_id": line, "units": 10, "free_units": 2,
                                            "unit_price": "96.00", "expiry_date": "2027-03-01"}])
    assert r.status_code == 201, r.text
    other = await fresh_supplier(client, owner)  # the helper makes one order per supplier
    oid2, (line2,) = await approved_order(owner, other, branch, [(soap, 5, "100.00")])
    r = await receive(client, owner, oid2, [{"order_line_id": line2, "units": 5,
                                             "unit_price": "104.00", "expiry_date": "2027-09-15"}])
    assert r.status_code == 201, r.text

    mine = [x for x in (await _rows(branch))[0] if x["product_id"] == soap["product_id"] or
            x["variant_id"] == soap["product_id"]]
    assert [(x["expires_on"], x["base_price"], x["quantity_received"], x["status"])
            for x in mine] == [("2027-03-01", "80.00", "12", "available"),
                               ("2027-09-15", "104.00", "5", "available")]
    assert mine[0]["batch_no"] != mine[1]["batch_no"]
    assert all(x["receipt_line_id"] for x in mine)


async def test_the_price_is_supplys_record_or_nothing(client, owner, branch):
    """A batch whose recorded base price is missing (voided) is sent without one: never a
    price worked out from elsewhere."""
    from app.core.db import get_sessionmaker
    from app.models import BasePrice

    supplier = await fresh_supplier(client, owner)
    tea = await new_product(client, owner, name="Tea BR")
    oid, (line,) = await approved_order(owner, supplier, branch, [(tea, 4, "250.00")])
    assert (await receive(client, owner, oid, [{"order_line_id": line, "units": 4}])
            ).status_code == 201
    async with get_sessionmaker()() as s, s.begin():
        for bp in await s.scalars(select(BasePrice).where(BasePrice.order_id == uuid.UUID(oid))):
            bp.voided_at = func.now()
    (row,) = [x for x in (await _rows(branch))[0] if x["receipt_no"] and
              x["supply_batch_id"] in await _batches_of(oid)]
    assert row["base_price"] is None


async def _batches_of(order_id) -> set[str]:
    from app.core.db import get_sessionmaker
    from app.models import Receipt, ReceiptLine

    async with get_sessionmaker()() as s:
        return {str(b) for b in await s.scalars(
            select(ReceiptLine.batch_id).join(Receipt, Receipt.receipt_id == ReceiptLine.receipt_id)
            .where(Receipt.order_id == uuid.UUID(order_id)))}


async def test_sending_reads_only_and_reports_what_online_kept(client, owner, branch):
    from app.core.db import get_sessionmaker
    from app.models import StockBatch, StockMove

    supplier = await fresh_supplier(client, owner)
    jam = await new_product(client, owner, name="Jam BR")
    oid, (line,) = await approved_order(owner, supplier, branch, [(jam, 3, "150.00")])
    assert (await receive(client, owner, oid, [{"order_line_id": line, "units": 3}])
            ).status_code == 201

    async def counts():
        async with get_sessionmaker()() as s:
            return (await s.scalar(select(func.count()).select_from(StockMove)),
                    await s.scalar(select(func.sum(StockBatch.qty_on_hand))))

    before = await counts()
    seen = []

    def online(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append((request.method, request.url.path, request.headers["authorization"], body))
        return httpx.Response(200, json={"stored": len(body["batches"]) - 1,
                                         "unmatched": [body["batches"][0]["batch_no"]]})

    from app.core.db import get_sessionmaker as sm
    async with httpx.AsyncClient(transport=httpx.MockTransport(online)) as c:
        with settings_override(**ON):
            done = await batch_report.run_once(sm(), c, force=True)
            assert await batch_report.run_once(sm(), c) is None  # not due again yet
    assert await counts() == before  # nothing posted again, no stock moved
    (method, path, auth, body), *_ = seen
    assert (method, path, auth) == ("PUT", "/internal/supply/batch-report", f"Bearer {'t' * 32}")
    branch_row = await _branch(branch)
    assert body["branch_id"] == str(branch_row.online_branch_id)
    result = done[branch_row.name]
    assert result["batches"] == len(body["batches"]) and result["not_in_online"]
    assert any(b["receipt_line_id"] for b in body["batches"])
    for b in body["batches"]:
        assert Decimal(b["supply_remaining"]) >= 0


async def test_off_unless_configured(client, owner, branch):
    with settings_override(online_api_url="", online_service_token="",
                           online_batch_report_minutes=15):
        assert batch_report.enabled() is False
    with settings_override(**{**ON, "online_batch_report_minutes": 0}):
        assert batch_report.enabled() is False
