"""Damaged goods at receiving (owner 2026-11-29): set aside without QR labels and photographed;
in stock and Finance (quarantine), never in the shop or on Online; the owner or a manager
decides replacement (the supplier's new goods take QR labels) or loss (write-off)."""

import json
from datetime import date, timedelta
from decimal import Decimal

import httpx
from sqlalchemy import func, select

from app.services import damaged
from tests.conftest import sign_in
from tests.test_drafts import EXP, _draft, _finish, _labels, _line, _order
from tests.test_supplier_auth import settings_override

ON = {"online_stock_in": True, "online_api_url": "http://online.test",
      "online_service_token": "t" * 32}
JPEG = bytes.fromhex("ffd8ffe000104a464946") + b"0" * 64


async def _photo(client, who, did, data=JPEG, kind="image/jpeg"):
    return await client.put(f"/receipt-drafts/{did}/damage-photos", headers={
        **who.headers, "Content-Type": kind}, content=data)


async def _list(client, who, receipt_no):
    r = await client.get("/stock/damaged", headers=who.headers)
    assert r.status_code == 200, r.text
    return [x for x in r.json()["lines"] if x["receipt_no"] == receipt_no]


async def _received_with_damage(client, owner, branch, *, good=20, bad=4, name="Sprite DMG"):
    oid, (l1,), _ = await _order(client, owner, branch, [(name, good + bad, "175.00")])
    qr = await _labels(client, owner, good)
    d = await _draft(client, owner, oid)
    did = d["draft_id"]
    assert (await _line(client, owner, did, order_line_id=l1, units=good,
                        labels=qr)).status_code == 201
    ph = await _photo(client, owner, did)
    assert ph.status_code == 201, ph.text
    r = await _line(client, owner, did, order_line_id=l1, units=bad, damaged=True,
                    expiry_date=None, labels=[], photo_ids=[ph.json()["photo_id"]],
                    mrp="200.00")
    assert r.status_code == 201, r.text
    return oid, did, r.json()


async def test_damaged_part_needs_a_photo_and_no_labels(client, owner, branch):
    oid, (l1,), _ = await _order(client, owner, branch, [("Coke DMG", 10, "100.00")])
    qr = await _labels(client, owner, 2)
    d = await _draft(client, owner, oid)
    did = d["draft_id"]
    r = await _line(client, owner, did, order_line_id=l1, units=2, damaged=True, labels=[])
    assert r.status_code == 422 and "photo" in r.text
    ph = (await _photo(client, owner, did)).json()["photo_id"]
    r = await _line(client, owner, did, order_line_id=l1, units=2, damaged=True, labels=qr,
                    photo_ids=[ph])
    assert r.status_code == 422 and "no QR" in r.text
    r = await _line(client, owner, did, order_line_id=l1, units=2, damaged=True, hold=True,
                    labels=[], photo_ids=[ph])
    assert r.status_code == 422
    # photos belong to damaged goods only; an ordinary line still needs its expiry
    r = await _line(client, owner, did, order_line_id=l1, units=2, labels=qr, photo_ids=[ph])
    assert r.status_code == 422 and "only for damaged" in r.text
    r = await _line(client, owner, did, order_line_id=l1, units=2, labels=qr, expiry_date=None)
    assert r.status_code == 422 and "expiry" in r.text
    # not a picture, or a picture of another type than it claims
    assert (await _photo(client, owner, did, data=b"hello")).status_code == 415
    # saved with its photo; a photo cannot sit on two products
    r = await _line(client, owner, did, order_line_id=l1, units=2, damaged=True, labels=[],
                    expiry_date=None, photo_ids=[ph])
    assert r.status_code == 201, r.text
    line = r.json()["lines"][0]
    assert (line["damaged"], line["photos"], r.json()["loose_photos"]) == (True, [ph], [])
    r = await _line(client, owner, did, order_line_id=l1, units=1, damaged=True, labels=[],
                    expiry_date=None, photo_ids=[ph])
    assert r.status_code == 422 and "photo" in r.text
    # removing the product removes its photo with it
    r = await client.delete(f"/receipt-drafts/{did}/lines/{line['draft_line_id']}",
                            headers=owner.headers)
    assert r.status_code == 200 and r.json()["lines"] == []
    r = await client.get(f"/stock/damaged/photos/{ph}", headers=owner.headers)
    assert r.status_code == 404


async def test_twenty_good_four_damaged_then_replaced(client, owner, branch):
    from app.core.db import get_sessionmaker
    from app.models import Label, OnlineStockSend, StockBatch

    with settings_override(**ON):
        oid, did, view = await _received_with_damage(client, owner, branch)
        rec = (await _finish(client, owner, did, invoice_total="4200.00")).json()
        assert rec["total"] == "4200.00"  # the bill is paid in full: all 24 in Finance
        rows = await _list(client, owner, rec["receipt_no"])
        assert [(x["units"], x["on_hand"], x["state"], len(x["photos"])) for x in rows] == [
            (4, 4, "waiting", 1)]
        row = rows[0]
        async with get_sessionmaker()() as s:
            # only the 20 good ones go to Online
            sends = await s.scalar(select(func.count()).select_from(OnlineStockSend).where(
                OnlineStockSend.receipt_id == rec["receipt_id"]))
            assert sends == 1
            bad = await s.scalar(select(StockBatch).where(
                StockBatch.batch_no == row["batch_no"]))
            assert (bad.status, bad.qty_on_hand) == ("quarantine", Decimal("4"))
        # the photo is served to staff
        r = await client.get(f"/stock/damaged/photos/{row['photos'][0]}", headers=owner.headers)
        assert r.status_code == 200 and r.content == JPEG

        # a damaged batch takes no labels and cannot be shipped
        qr = await _labels(client, owner, 4)
        r = await client.post(f"/stock/batches/{bad.batch_id}/labels", headers=owner.headers,
                              json={"numbers": qr[:1]})
        assert r.status_code == 409
        # new goods before the decision are refused
        line_id = row["receipt_line_id"]
        r = await client.post(f"/stock/damaged/{line_id}/replace", headers=owner.headers,
                              json={"numbers": qr, "expiry_date": EXP})
        assert r.status_code == 409

        r = await client.post(f"/stock/damaged/{line_id}/decide", headers=owner.headers,
                              json={"decision": "replace", "note": "Nishi sends 4 new"})
        assert r.status_code == 200 and r.json()["state"] == "replace_due", r.text
        # one label per new unit
        r = await client.post(f"/stock/damaged/{line_id}/replace", headers=owner.headers,
                              json={"numbers": qr[:3], "expiry_date": EXP})
        assert r.status_code == 422 and "4 QR" in r.text
        r = await client.post(f"/stock/damaged/{line_id}/replace", headers=owner.headers,
                              json={"numbers": qr, "expiry_date": EXP})
        assert r.status_code == 200, r.text
        out = r.json()
        assert (out["units"], out["online"]) == (4, "pending")
        async with get_sessionmaker()() as s:
            bad = await s.get(StockBatch, bad.batch_id)
            new = await s.get(StockBatch, out["batch_id"])
            assert (bad.qty_on_hand, bad.value_on_hand) == (Decimal("0"), Decimal("0"))
            assert (new.status, new.qty_on_hand, new.value_on_hand) == (
                "available", Decimal("4"), Decimal("700.00"))
            linked = await s.scalar(select(func.count()).select_from(Label).where(
                Label.batch_id == new.batch_id, Label.status == "linked"))
            assert linked == 4
        assert (await _list(client, owner, rec["receipt_no"]))[0]["state"] == "replaced"
        r = await client.post(f"/stock/damaged/{line_id}/replace", headers=owner.headers,
                              json={"numbers": qr, "expiry_date": EXP})
        assert r.status_code == 409

        sent: list = []

        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            sent.append(body)
            return httpx.Response(200, json={"results": [
                {"line_id": ln["line_id"], "status": "added"} for ln in body["lines"]]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            await damaged.run_once(get_sessionmaker(), c)
            await damaged.run_once(get_sessionmaker(), c)  # once only
        mine = [ln for b in sent for ln in b["lines"] if str(ln["line_id"]) == str(line_id)]
        assert len(mine) == 1 and mine[0]["units"] == 4 and mine[0]["mrp"] == "200.00"
        assert (await _list(client, owner, rec["receipt_no"]))[0]["online"] == "sent"


async def test_loss_goes_through_the_write_off_approval(client, owner, accountant, branch):
    oid, did, _ = await _received_with_damage(client, owner, branch, good=2, bad=3,
                                              name="Matches DMG")
    rec = (await _finish(client, owner, did)).json()
    line_id = (await _list(client, owner, rec["receipt_no"]))[0]["receipt_line_id"]
    manager = await sign_in(client, "branch_manager", [str(branch)])
    # the accountant sees the list but does not decide
    r = await client.post(f"/stock/damaged/{line_id}/decide", headers=accountant.headers,
                          json={"decision": "loss"})
    assert r.status_code == 403
    r = await client.post(f"/stock/damaged/{line_id}/decide", headers=manager.headers,
                          json={"decision": "loss", "note": "crushed"})
    assert r.status_code == 200 and r.json()["state"] == "loss_pending", r.text
    row = (await _list(client, owner, rec["receipt_no"]))[0]
    adj_no = row["adjustment_no"]
    assert adj_no
    adjs = (await client.get("/stock/adjustments", headers=accountant.headers)).json()
    adj = next(a for a in (adjs["items"] if isinstance(adjs, dict) else adjs)
               if a["adjustment_no"] == adj_no)
    assert adj["reason"] == "damaged"
    # rejected: they may decide again (here: replacement after all)
    r = await client.post(f"/stock/adjustments/{adj['adjustment_id']}/reject",
                          headers=accountant.headers, json={"reason": "ask Nishi first"})
    assert r.status_code == 200, r.text
    assert (await _list(client, owner, rec["receipt_no"]))[0]["state"] == "loss_rejected"
    r = await client.post(f"/stock/damaged/{line_id}/decide", headers=manager.headers,
                          json={"decision": "loss"})
    assert r.status_code == 200
    adj_no = (await _list(client, owner, rec["receipt_no"]))[0]["adjustment_no"]
    adjs = (await client.get("/stock/adjustments", headers=accountant.headers)).json()
    adj = next(a for a in (adjs["items"] if isinstance(adjs, dict) else adjs)
               if a["adjustment_no"] == adj_no)
    r = await client.post(f"/stock/adjustments/{adj['adjustment_id']}/approve",
                          headers=accountant.headers)
    assert r.status_code == 200, r.text
    row = (await _list(client, owner, rec["receipt_no"]))[0]
    assert (row["state"], row["on_hand"]) == ("loss", 0)
    # decided for good
    r = await client.post(f"/stock/damaged/{line_id}/decide", headers=owner.headers,
                          json={"decision": "replace"})
    assert r.status_code == 409


async def test_owner_loss_posts_at_once_and_other_branches_cannot_see(client, owner, branch,
                                                                      other_branch):
    oid, did, _ = await _received_with_damage(client, owner, branch, good=1, bad=2,
                                              name="Jam DMG")
    rec = (await _finish(client, owner, did)).json()
    row = (await _list(client, owner, rec["receipt_no"]))[0]
    stranger = await sign_in(client, "branch_manager", [str(other_branch)])
    assert await _list(client, stranger, rec["receipt_no"]) == []
    r = await client.post(f"/stock/damaged/{row['receipt_line_id']}/decide",
                          headers=stranger.headers, json={"decision": "loss"})
    assert r.status_code == 404
    r = await client.get(f"/stock/damaged/photos/{row['photos'][0]}", headers=stranger.headers)
    assert r.status_code == 404
    r = await client.post(f"/stock/damaged/{row['receipt_line_id']}/decide",
                          headers=owner.headers, json={"decision": "loss"})
    assert r.status_code == 200 and r.json()["state"] == "loss"


async def test_damaged_expiry_is_optional_but_checked_when_given(client, owner, branch):
    oid, (l1,), _ = await _order(client, owner, branch, [("Milk DMG", 3, "100.00")])
    d = await _draft(client, owner, oid)
    ph = (await _photo(client, owner, d["draft_id"])).json()["photo_id"]
    past = str(date.today() - timedelta(days=1))
    r = await _line(client, owner, d["draft_id"], order_line_id=l1, units=3, damaged=True,
                    labels=[], photo_ids=[ph], expiry_date=past)
    assert r.status_code == 422 and "expiry" in r.text
