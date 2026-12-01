"""One QR per box (owner 2026-12-01): a box QR covers its box; packing scans it once and the
order line's quantity is taken from it; counting by box QR; held take-in by box."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from tests.stock_helpers import approved_order, batch_qty, fresh_supplier, new_product, receive
from tests.test_drafts import _draft, _finish, _labels, _line, _order
from tests.test_picks import H, _online_branch, _token, body, event  # noqa: F401 (_token)


async def _invariant(batch_id):
    """Pieces still under QRs never exceed what the batch holds."""
    from app.core.db import get_sessionmaker
    from app.models import Label, StockBatch

    async with get_sessionmaker()() as s:
        left = await s.scalar(select(func.coalesce(func.sum(Label.units - Label.units_out), 0))
                              .where(Label.batch_id == uuid.UUID(str(batch_id))))
        on_hand = (await s.get(StockBatch, uuid.UUID(str(batch_id)))).qty_on_hand
    assert Decimal(left) <= on_hand, (left, on_hand)
    return int(left)


async def _look(client, owner, number):
    r = await client.get(f"/labels/{number}", headers=owner.headers)
    assert r.status_code == 200, r.text
    return r.json()


async def _boxed(client, owner, branch, *, boxes, size, loose=0, name="Biscuit BX"):
    """A product received by the web Receive with box QRs (+ loose piece QRs)."""
    product = await new_product(client, owner, name=name)
    supplier = await fresh_supplier(client, owner)
    units = boxes * size + loose
    oid, (line,) = await approved_order(owner, supplier, branch, [(product, units, "100.00")])
    qr = await _labels(client, owner, boxes + loose)
    r = await receive(client, owner, oid, [{"order_line_id": line, "units": units,
                                            "box_labels": qr[:boxes], "box_size": size,
                                            "labels": qr[boxes:]}])
    assert r.status_code == 201, r.text
    return product, r.json()["lines"][0]["batch_id"], qr[:boxes], qr[boxes:]


async def test_staff_app_receives_boxes_and_loose_pieces(client, owner, branch):
    oid, (l1,), (prod,) = await _order(client, owner, branch, [("Munchee BX", 53, "100.00")])
    qr = await _labels(client, owner, 8)
    d = await _draft(client, owner, oid)
    did = d["draft_id"]
    # a wrong sum is refused with a clear message: 2 x 24 + 4 = 52, not 53
    r = await _line(client, owner, did, order_line_id=l1, units=53, box_labels=qr[:2],
                    box_size=24, labels=qr[2:6])
    assert r.status_code == 422 and "2 boxes x 24 + 4 loose = 52" in r.text, r.text
    r = await _line(client, owner, did, order_line_id=l1, units=53, box_labels=qr[:2],
                    labels=qr[2:7])
    assert r.status_code == 422 and "pieces are in one box" in r.text
    r = await _line(client, owner, did, order_line_id=l1, units=53, box_labels=qr[:2],
                    box_size=24, labels=qr[2:7])
    assert r.status_code == 201, r.text
    saved = r.json()["lines"][0]
    assert (sorted(saved["box_labels"]), saved["box_size"], len(saved["labels"])) == (
        sorted(qr[:2]), 24, 5)
    rec = (await _finish(client, owner, did, invoice_total="5300.00")).json()
    batch_id = rec["lines"][0]["batch_id"]
    assert await _invariant(batch_id) == 53
    box = await _look(client, owner, qr[0])
    assert (box["is_box"], box["units"], box["left"], box["status"]) == (True, 24, 24, "linked")
    piece = await _look(client, owner, qr[2])
    assert (piece["is_box"], piece["units"], piece["left"]) == (False, 1, 1)
    batches = (await client.get("/stock/batches", headers=owner.headers,
                                params={"product_id": rec["lines"][0]["product_id"]})).json()
    assert next(b for b in batches if b["batch_id"] == batch_id)["labelled"] == 53

    # next delivery of the same product offers last time's box size
    supplier = await fresh_supplier(client, owner)
    oid2, _ = await approved_order(owner, supplier, branch, [(prod, 24, "100.00")])
    d2 = await _draft(client, owner, oid2)
    assert d2["order_lines"][0]["box_size"] == 24
    # a box QR on a held or damaged part is refused
    r = await _line(client, owner, d2["draft_id"], order_line_id=d2["order_lines"][0][
        "order_line_id"], units=24, box_labels=[qr[7]], box_size=24, hold=True)
    assert r.status_code == 422 and "take no QR labels" in r.text


async def test_web_receive_checks_the_box_sum(client, owner, branch):
    product = await new_product(client, owner, name="Stix BX")
    supplier = await fresh_supplier(client, owner)
    oid, (line,) = await approved_order(owner, supplier, branch, [(product, 48, "50.00")])
    qr = await _labels(client, owner, 2)
    r = await receive(client, owner, oid, [{"order_line_id": line, "units": 48,
                                            "box_labels": qr, "box_size": 20}])
    assert r.status_code == 422 and "2 boxes x 20 + 0 loose = 40" in r.text


async def test_one_scan_takes_the_order_quantity(client, owner, branch):
    product, batch_id, (box,), loose = await _boxed(client, owner, branch, boxes=1, size=24,
                                                    loose=2)
    ob = await _online_branch(branch)
    a, ia = uuid.uuid4(), uuid.uuid4()
    r = await client.post("/internal/online/pick", headers=H,
                          json=body(a, ia, ob, product, box, qty=3))
    assert r.status_code == 200, r.text
    assert r.json()["scanned_units"] == 3 and r.json()["scans"][0]["qty"] == "3"
    # all 3 are scanned: another scan is refused
    r = await client.post("/internal/online/pick", headers=H,
                          json=body(a, ia, ob, product, loose[0], qty=3))
    assert r.status_code == 422 and "already scanned" in r.json()["detail"]
    assert (await _look(client, owner, box))["left"] == 21

    b, ib = uuid.uuid4(), uuid.uuid4()
    r = await client.post("/internal/online/pick", headers=H,
                          json=body(b, ib, ob, product, box, qty=2))
    assert r.status_code == 200 and r.json()["scanned_units"] == 2, r.text
    assert (await _look(client, owner, box))["left"] == 19
    # a mistaken scan is taken back: the 2 are free again
    r = await client.post("/internal/online/unpick", headers=H,
                          json={"online_order_id": str(b), "label": box})
    assert r.status_code == 200
    assert (await _look(client, owner, box))["left"] == 21
    assert (await client.post("/internal/online/pick", headers=H,
                              json=body(b, ib, ob, product, box, qty=2))).status_code == 200

    assert await event("delivered", a) == "consumed:1"
    look = await _look(client, owner, box)
    assert (look["status"], look["units_out"], look["left"]) == ("linked", 3, 19)
    assert next(iter((await batch_qty(client, owner, product)).values())) in ("23", "23.000")
    await _invariant(batch_id)

    # the box has fewer than needed: it gives what it has, the line shows the rest is due
    c, ic = uuid.uuid4(), uuid.uuid4()
    r = await client.post("/internal/online/pick", headers=H,
                          json=body(c, ic, ob, product, box, qty=20))
    assert r.status_code == 200 and r.json()["scanned_units"] == 19
    e = uuid.uuid4()
    r = await client.post("/internal/online/pick", headers=H,
                          json=body(e, uuid.uuid4(), ob, product, box, qty=1))
    assert r.status_code == 409 and "empty" in r.json()["detail"]
    # the 20th comes from a loose piece QR, one scan = one piece as always
    r = await client.post("/internal/online/pick", headers=H,
                          json=body(c, ic, ob, product, loose[0], qty=20))
    assert r.status_code == 200 and r.json()["scanned_units"] == 20

    assert await event("delivered", b) == "consumed:1"
    assert await event("delivered", c) == "consumed:2"
    look = await _look(client, owner, box)
    assert (look["status"], look["units_out"], look["left"]) == ("used", 24, 0)
    assert await _invariant(batch_id) == 1  # one loose piece left

    # one piece comes back from order c: it goes back into the box
    lines = [{"order_item_id": str(ic), "quantity": 20}]
    back = f"{date.today()}T05:00:00+00:00"
    assert await event("refunded", c, number="SB-T1", lines=lines, return_received_at=back,
                       returned=[{"order_item_id": str(ic), "quantity": 1}]) == "returned:1"
    await _invariant(batch_id)
    left = (await _look(client, owner, box))["left"] + (await _look(client, owner,
                                                                    loose[0]))["left"]
    assert left == 1


async def test_count_by_box_qr(client, owner, branch):
    product, batch_id, (box,), _ = await _boxed(client, owner, branch, boxes=1, size=24,
                                                name="Cracker BX")
    ob = await _online_branch(branch)
    o, i = uuid.uuid4(), uuid.uuid4()
    assert (await client.post("/internal/online/pick", headers=H,
                              json=body(o, i, ob, product, box, qty=6))).status_code == 200
    r = await client.post(f"/labels/{box}/count", headers=owner.headers, json={"counted": 17})
    assert r.status_code == 409 and "order not sent" in r.text
    assert await event("delivered", o) == "consumed:1"
    assert (await _look(client, owner, box))["left"] == 18
    r = await client.post(f"/labels/{box}/count", headers=owner.headers, json={"counted": 25})
    assert r.status_code == 422
    r = await client.post(f"/labels/{box}/count", headers=owner.headers, json={"counted": 17})
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["expected"], out["counted"], out["difference"], out["status"]) == (
        18, 17, -1, "posted")  # the owner's own count posts at once
    look = await _look(client, owner, box)
    assert (look["units_out"], look["left"]) == (7, 17)
    assert await _invariant(batch_id) == 17
    r = await client.post(f"/labels/{box}/count", headers=owner.headers, json={"counted": 17})
    assert r.json()["status"] == "matches"


async def test_held_part_taken_in_by_box(client, owner, branch):
    oid, (l1,), _ = await _order(client, owner, branch, [("Wafer BX", 50, "40.00")])
    qr = await _labels(client, owner, 3)
    d = await _draft(client, owner, oid)
    r = await _line(client, owner, d["draft_id"], order_line_id=l1, units=50, hold=True,
                    labels=[])
    assert r.status_code == 201, r.text
    rec = (await _finish(client, owner, d["draft_id"], invoice_total="2000.00")).json()
    rows = [x for x in (await client.get("/stock/held", headers=owner.headers)).json()["lines"]
            if x["batch_no"].startswith(rec["receipt_no"])]
    line_id = rows[0]["receipt_line_id"]
    r = await client.post(f"/stock/held/{line_id}/release", headers=owner.headers,
                          json={"box_numbers": qr[:3], "box_size": 24})
    assert r.status_code == 422 and "72 pieces but only 50" in r.text
    r = await client.post(f"/stock/held/{line_id}/release", headers=owner.headers,
                          json={"box_numbers": qr[:2], "box_size": 24, "numbers": [qr[2]]})
    assert r.status_code == 200, r.text
    assert (r.json()["units"], r.json()["left"]) == (49, 1)
    assert (await _look(client, owner, qr[0]))["units"] == 24
    await _invariant(rows[0]["batch_id"])
