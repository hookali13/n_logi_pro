from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from n_logi_pro.api.deps import get_db_session
from n_logi_pro.api.routes.inventory import list_batches_stock
from n_logi_pro.api.schemas import ValuationReportOut

router = APIRouter(prefix="/valuation", tags=["valuation"])


@router.get("", response_model=ValuationReportOut)
def get_stock_valuation(
    warehouse_id: int | None = Query(default=None),
    unit_price: float = Query(default=100.0, ge=0.0),
    currency: str = Query(default="DZD", min_length=1, max_length=16),
    session: Session = Depends(get_db_session),
) -> ValuationReportOut:
    batches = list_batches_stock(
        warehouse_id=warehouse_id,
        unit_price=unit_price,
        session=session,
    )
    total_val = round(sum(b.total_value for b in batches), 4)
    avail_val = round(sum(b.available_value for b in batches), 4)
    return ValuationReportOut(
        warehouse_id=warehouse_id,
        currency=currency.strip(),
        batch_count=len(batches),
        total_value=total_val,
        available_value=avail_val,
        batches=batches,
    )
