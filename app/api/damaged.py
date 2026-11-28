"""Damaged goods at receiving (owner 2026-11-29): the list, the owner/manager's decision
(replacement or loss), taking in the supplier's new goods, and the photos
(app/services/damaged.py)."""

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, client_ip, require, scoped_branches
from app.core.db import get_db
from app.services import damaged, labels
from app.services.actors import Actor

router = APIRouter(tags=["damaged goods"])


def _actor(p: Principal, request: Request) -> Actor:
    return Actor(user_id=p.user_id, role=p.role, ip_address=client_ip(request))


class DecideIn(BaseModel):
    decision: str = Field(pattern="^(replace|loss)$")
    note: str | None = Field(default=None, max_length=500)


class ReplaceIn(BaseModel):
    numbers: list[str] = Field(default=[], max_length=1000)
    start: str | None = None  # or a strip of labels: the next `count` unused from `start`
    count: int | None = Field(default=None, gt=0, le=1000)
    expiry_date: date
    mfg_date: date | None = None


@router.get("/stock/damaged")
async def damaged_goods(branch_id: uuid.UUID | None = None, open_only: bool = False,
                        p: Principal = Depends(require("stock.read")),
                        db: AsyncSession = Depends(get_db)):
    scope = scoped_branches(p, branch_id)
    lines = await damaged.listing(db, scope, open_only=open_only)
    return {"summary": await damaged.summary(db, scope), "lines": lines,
            "can_decide": p.role in damaged.DECIDERS}


@router.get("/stock/damaged/summary")
async def damaged_summary(branch_id: uuid.UUID | None = None,
                          p: Principal = Depends(require("stock.read")),
                          db: AsyncSession = Depends(get_db)):
    return await damaged.summary(db, scoped_branches(p, branch_id))


@router.post("/stock/damaged/{receipt_line_id}/decide")
async def decide(receipt_line_id: uuid.UUID, body: DecideIn, request: Request,
                 p: Principal = Depends(require("stock.adjust")),
                 db: AsyncSession = Depends(get_db)):
    return await damaged.decide(db, _actor(p, request), receipt_line_id,
                                decision=body.decision, note=body.note,
                                scope=scoped_branches(p, None))


@router.post("/stock/damaged/{receipt_line_id}/replace")
async def replace(receipt_line_id: uuid.UUID, body: ReplaceIn, request: Request,
                  p: Principal = Depends(require("grn.create")),
                  db: AsyncSession = Depends(get_db)):
    numbers = list(body.numbers)
    if body.start is not None:
        if numbers or body.count is None:
            raise HTTPException(status_code=422, detail="give either numbers, or start with count")
        numbers = await labels.next_free(db, start=body.start, count=body.count)
    return await damaged.replace(db, _actor(p, request), receipt_line_id, numbers=numbers,
                                 expiry_date=body.expiry_date, mfg_date=body.mfg_date,
                                 scope=scoped_branches(p, None))


@router.post("/stock/damaged/{receipt_line_id}/retry", status_code=204)
async def retry(receipt_line_id: uuid.UUID, request: Request,
                p: Principal = Depends(require("grn.create")),
                db: AsyncSession = Depends(get_db)):
    await damaged.retry(db, _actor(p, request), receipt_line_id, scoped_branches(p, None))
    return Response(status_code=204)


@router.get("/stock/damaged/photos/{photo_id}")
async def photo(photo_id: uuid.UUID, p: Principal = Depends(require("stock.read")),
                db: AsyncSession = Depends(get_db)):
    row = await damaged.photo(db, photo_id, scoped_branches(p, None))
    return Response(content=row.data, media_type=row.content_type,
                    headers={"Cache-Control": "private, max-age=3600",
                             "X-Content-Type-Options": "nosniff"})
