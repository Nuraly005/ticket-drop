"""HTTP layer for module 3: hold, pay, cancel."""
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import orders_service
from deps import current_user
from idempotency import ServiceError

router = APIRouter(tags=["orders"])


class HoldRequest(BaseModel):
    tier_id: int = Field(gt=0)
    qty: int = Field(ge=1, le=10)


def _run(fn, *args):
    try:
        status_code, body = fn(*args)
    except ServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.detail)
    return JSONResponse(status_code=status_code, content=body)


@router.post("/drops/{drop_id}/hold", status_code=201)
def hold(
    drop_id: int,
    data: HoldRequest,
    idempotency_key: str | None = Header(default=None, max_length=255),
    user: dict = Depends(current_user),
):
    """Reserve seats for 5 minutes. Requires an Idempotency-Key header."""
    if not idempotency_key:
        raise HTTPException(status_code=400, detail="Idempotency-Key header is required")
    return _run(
        orders_service.create_hold,
        user["id"], drop_id, data.tier_id, data.qty, idempotency_key,
    )


@router.post("/orders/{order_id}/pay")
def pay(
    order_id: int,
    idempotency_key: str | None = Header(default=None, max_length=255),
    user: dict = Depends(current_user),
):
    """Pay for a pending order. Paying twice returns the same payment."""
    return _run(orders_service.pay_order, user["id"], order_id, idempotency_key)


@router.delete("/orders/{order_id}")
def cancel(order_id: int, user: dict = Depends(current_user)):
    """Cancel: pending -> seats released; paid -> refunded while the drop is still open."""
    return _run(orders_service.cancel_order, user["id"], order_id)