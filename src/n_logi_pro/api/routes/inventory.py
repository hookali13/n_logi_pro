from __future__ import annotations

import json
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from n_logi_pro.api.deps import get_db_session
from n_logi_pro.api.schemas import (
    BatchActionOut,
    BatchCreateIn,
    BatchReleaseIn,
    BatchReserveIn,
    BatchStockOut,
    ProductCreateIn,
    ProductOut,
    StockMovementOut,
    StorageZoneCreateIn,
    StorageZoneOut,
    WarehouseCreateIn,
    WarehouseOut,
    WarehouseSummaryOut,
)
from n_logi_pro.domain.models import MovementType
from n_logi_pro.infrastructure import repositories_sqlite as repo_mod

router = APIRouter(prefix="/inventory", tags=["inventory"])


def _parse_compat_types(raw_json: str | None) -> list[str]:
    if not raw_json:
        return []
    try:
        parsed = json.loads(raw_json)
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except Exception:
        return []


def _record_movement(
    session: Session,
    *,
    batch_id: int,
    movement_type: MovementType,
    quantity: float,
    source_zone_id: int | None = None,
    target_zone_id: int | None = None,
    reason: str = "",
) -> None:
    mv_orm = getattr(repo_mod, "StockMovementORM", None)
    if mv_orm is None:
        return
    session.add(
        mv_orm(
            batch_id=int(batch_id),
            movement_type=movement_type.value,
            quantity=round(float(quantity), 6),
            source_zone_id=source_zone_id,
            target_zone_id=target_zone_id,
            reason=reason,
        )
    )


@router.get("/warehouses", response_model=list[WarehouseSummaryOut])
def list_warehouses_inventory(
    session: Session = Depends(get_db_session),
) -> list[WarehouseSummaryOut]:
    warehouses = list(
        session.scalars(select(repo_mod.WarehouseORM).order_by(repo_mod.WarehouseORM.id.asc())).all()
    )
    zones = list(session.scalars(select(repo_mod.StorageZoneORM)).all())
    batches = list(session.scalars(select(repo_mod.StockBatchORM)).all())

    zone_to_wh: dict[int, int] = {}
    wh_zone_counts: dict[int, int] = {}
    for z_orm in zones:
        z_dom = repo_mod._zone_to_domain(z_orm) if hasattr(repo_mod, "_zone_to_domain") else z_orm
        zid = getattr(z_dom, "id", None)
        wid = getattr(z_dom, "warehouse_id", None)
        if zid is not None and wid is not None:
            zone_to_wh[int(zid)] = int(wid)
            wh_zone_counts[int(wid)] = wh_zone_counts.get(int(wid), 0) + 1

    wh_batch_counts: dict[int, int] = {}
    wh_total_qty: dict[int, float] = {}
    wh_avail_qty: dict[int, float] = {}
    for b in batches:
        zid = getattr(b, "zone_id", None)
        if zid is None or int(zid) not in zone_to_wh:
            continue
        wid = zone_to_wh[int(zid)]
        qty = float(getattr(b, "quantity", 0.0) or 0.0)
        res = float(getattr(b, "reserved_quantity", 0.0) or 0.0)
        avail = max(0.0, qty - res)
        wh_batch_counts[wid] = wh_batch_counts.get(wid, 0) + 1
        wh_total_qty[wid] = round(wh_total_qty.get(wid, 0.0) + qty, 6)
        wh_avail_qty[wid] = round(wh_avail_qty.get(wid, 0.0) + avail, 6)

    result: list[WarehouseSummaryOut] = []
    for w in warehouses:
        wid = int(getattr(w, "id"))
        result.append(
            WarehouseSummaryOut(
                id=wid,
                name=str(getattr(w, "name", "") or ""),
                location=str(getattr(w, "location", "") or ""),
                zone_count=wh_zone_counts.get(wid, 0),
                batch_count=wh_batch_counts.get(wid, 0),
                total_quantity=wh_total_qty.get(wid, 0.0),
                available_quantity=wh_avail_qty.get(wid, 0.0),
            )
        )
    return result


@router.post("/warehouses", response_model=WarehouseOut, status_code=status.HTTP_201_CREATED)
def create_warehouse(
    payload: WarehouseCreateIn,
    session: Session = Depends(get_db_session),
) -> WarehouseOut:
    row = repo_mod.WarehouseORM(
        name=payload.name.strip(),
        location=payload.location.strip(),
    )
    session.add(row)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Un entrepot avec ce nom existe deja.",
        ) from exc
    session.refresh(row)
    return WarehouseOut(id=int(row.id), name=row.name, location=row.location)


@router.post("/zones", response_model=StorageZoneOut, status_code=status.HTTP_201_CREATED)
def create_zone(
    payload: StorageZoneCreateIn,
    session: Session = Depends(get_db_session),
) -> StorageZoneOut:
    wh = session.get(repo_mod.WarehouseORM, payload.warehouse_id)
    if wh is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Entrepot introuvable.",
        )
    compat = [t.strip() for t in payload.compatible_product_types if t.strip()]
    row = repo_mod.StorageZoneORM(
        warehouse_id=payload.warehouse_id,
        code=payload.code.strip(),
        compatible_product_types_json=json.dumps(compat),
        max_capacity_kg=payload.max_capacity_kg,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return StorageZoneOut(
        id=int(row.id),
        warehouse_id=int(row.warehouse_id),
        code=row.code,
        compatible_product_types=_parse_compat_types(row.compatible_product_types_json),
        max_capacity_kg=row.max_capacity_kg,
    )


@router.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreateIn,
    session: Session = Depends(get_db_session),
) -> ProductOut:
    row = repo_mod.ProductORM(
        sku=payload.sku.strip(),
        name=payload.name.strip(),
        product_type=payload.product_type.strip(),
        unit=payload.unit.strip(),
    )
    session.add(row)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Un produit avec ce SKU existe deja.",
        ) from exc
    session.refresh(row)
    return ProductOut(
        id=int(row.id),
        sku=row.sku,
        name=row.name,
        product_type=row.product_type,
        unit=row.unit,
    )


@router.get("/batches", response_model=list[BatchStockOut])
def list_batches_stock(
    warehouse_id: int | None = Query(default=None),
    unit_price: float = Query(default=100.0, ge=0.0),
    session: Session = Depends(get_db_session),
) -> list[BatchStockOut]:
    prod_orm = getattr(repo_mod, "ProductORM", None)
    zones = list(session.scalars(select(repo_mod.StorageZoneORM)).all())
    zone_info: dict[int, tuple[int | None, str]] = {}
    for z_orm in zones:
        z_dom = repo_mod._zone_to_domain(z_orm) if hasattr(repo_mod, "_zone_to_domain") else z_orm
        zid = getattr(z_dom, "id", None)
        wid = getattr(z_dom, "warehouse_id", None)
        if zid is not None:
            zone_info[int(zid)] = (
                int(wid) if wid is not None else None,
                str(getattr(z_dom, "code", "") or ""),
            )

    prods: dict[int, object] = {}
    if prod_orm is not None:
        for p in session.scalars(select(prod_orm)).all():
            pid = getattr(p, "id", None)
            if pid is not None:
                prods[int(pid)] = p

    batches = list(
        session.scalars(select(repo_mod.StockBatchORM).order_by(repo_mod.StockBatchORM.id.asc())).all()
    )
    items: list[BatchStockOut] = []
    for b in batches:
        zid = getattr(b, "zone_id", None)
        z_meta = zone_info.get(int(zid)) if zid is not None else (None, "")
        wid = z_meta[0]
        if warehouse_id is not None and wid != warehouse_id:
            continue

        qty = round(float(getattr(b, "quantity", 0.0) or 0.0), 6)
        res = round(float(getattr(b, "reserved_quantity", 0.0) or 0.0), 6)
        avail = round(max(0.0, qty - res), 6)
        pid = getattr(b, "product_id", None)
        p_obj = prods.get(int(pid)) if pid is not None else None

        price = float(unit_price)
        for src_obj in (b, p_obj):
            if src_obj is not None:
                for attr in ("unit_price", "price", "unit_cost"):
                    val = getattr(src_obj, attr, None)
                    if val is not None:
                        try:
                            price = float(val)
                            break
                        except (TypeError, ValueError):
                            pass

        items.append(
            BatchStockOut(
                batch_id=getattr(b, "id", None),
                batch_code=str(getattr(b, "batch_code", "") or ""),
                warehouse_id=wid,
                zone_id=int(zid) if zid is not None else None,
                zone_code=z_meta[1],
                product_id=int(pid) if pid is not None else None,
                sku=getattr(p_obj, "sku", None) if p_obj is not None else None,
                product_name=str(getattr(p_obj, "name", "") or "") if p_obj is not None else "",
                quantity=qty,
                reserved_quantity=res,
                available_quantity=avail,
                unit_price=round(price, 4),
                total_value=round(qty * price, 4),
                available_value=round(avail * price, 4),
                expires_at=getattr(b, "expires_at", None),
            )
        )
    return items


@router.post("/batches", response_model=BatchActionOut, status_code=status.HTTP_201_CREATED)
def create_batch(
    payload: BatchCreateIn,
    session: Session = Depends(get_db_session),
) -> BatchActionOut:
    if payload.reserved_quantity > payload.quantity:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La quantite reservee ne peut pas depasser la quantite totale.",
        )

    prod = session.get(repo_mod.ProductORM, payload.product_id)
    if prod is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Produit introuvable.")

    zone = session.get(repo_mod.StorageZoneORM, payload.zone_id)
    if zone is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zone introuvable.")

    compat = _parse_compat_types(zone.compatible_product_types_json)
    if compat and prod.product_type not in compat:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Type de produit incompatible avec cette zone.",
        )

    if zone.max_capacity_kg is not None:
        existing_batches = list(
            session.scalars(
                select(repo_mod.StockBatchORM).where(repo_mod.StockBatchORM.zone_id == zone.id)
            ).all()
        )
        current_zone_qty = sum(float(b.quantity or 0.0) for b in existing_batches)
        if current_zone_qty + payload.quantity > float(zone.max_capacity_kg) + 1e-9:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Capacite maximale de la zone depassee.",
            )

    row = repo_mod.StockBatchORM(
        product_id=payload.product_id,
        zone_id=payload.zone_id,
        batch_code=payload.batch_code.strip(),
        quantity=float(payload.quantity),
        reserved_quantity=float(payload.reserved_quantity),
        expires_at=payload.expires_at,
    )
    session.add(row)
    session.flush()

    _record_movement(
        session,
        batch_id=int(row.id),
        movement_type=MovementType.INBOUND,
        quantity=float(row.quantity),
        target_zone_id=int(row.zone_id),
        reason=f"Creation du lot {row.batch_code}",
    )

    session.commit()
    session.refresh(row)

    avail = round(max(0.0, float(row.quantity) - float(row.reserved_quantity)), 6)
    return BatchActionOut(
        id=int(row.id),
        product_id=int(row.product_id),
        zone_id=int(row.zone_id),
        batch_code=row.batch_code,
        quantity=float(row.quantity),
        reserved_quantity=float(row.reserved_quantity),
        available_quantity=avail,
        expires_at=row.expires_at,
    )


@router.post("/batches/{batch_id}/reserve", response_model=BatchActionOut)
def reserve_batch_stock(
    batch_id: int,
    payload: BatchReserveIn,
    session: Session = Depends(get_db_session),
) -> BatchActionOut:
    row = session.get(repo_mod.StockBatchORM, batch_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lot introuvable.")

    qty = float(row.quantity or 0.0)
    res = float(row.reserved_quantity or 0.0)
    avail = qty - res
    if payload.quantity > avail + 1e-9:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quantite disponible insuffisante pour la reservation.",
        )

    row.reserved_quantity = round(res + float(payload.quantity), 6)
    _record_movement(
        session,
        batch_id=int(row.id),
        movement_type=MovementType.ADJUSTMENT,
        quantity=float(payload.quantity),
        source_zone_id=int(row.zone_id),
        target_zone_id=int(row.zone_id),
        reason=f"RESERVATION sur le lot {row.batch_code}",
    )
    session.commit()
    session.refresh(row)

    new_avail = round(max(0.0, float(row.quantity) - float(row.reserved_quantity)), 6)
    return BatchActionOut(
        id=int(row.id),
        product_id=int(row.product_id),
        zone_id=int(row.zone_id),
        batch_code=row.batch_code,
        quantity=float(row.quantity),
        reserved_quantity=float(row.reserved_quantity),
        available_quantity=new_avail,
        expires_at=row.expires_at,
    )


@router.post("/batches/{batch_id}/release", response_model=BatchActionOut)
def release_batch_stock(
    batch_id: int,
    payload: BatchReleaseIn,
    session: Session = Depends(get_db_session),
) -> BatchActionOut:
    row = session.get(repo_mod.StockBatchORM, batch_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lot introuvable.")

    res = float(row.reserved_quantity or 0.0)
    if payload.quantity > res + 1e-9:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quantite a liberer superieure a la quantite reservee.",
        )

    row.reserved_quantity = round(max(0.0, res - float(payload.quantity)), 6)
    reason_text = payload.reason.strip() if payload.reason and payload.reason.strip() else "Liberation de stock reserve"
    _record_movement(
        session,
        batch_id=int(row.id),
        movement_type=MovementType.ADJUSTMENT,
        quantity=float(payload.quantity),
        source_zone_id=int(row.zone_id),
        target_zone_id=int(row.zone_id),
        reason=f"LIBERATION ({row.batch_code}) : {reason_text}",
    )
    session.commit()
    session.refresh(row)

    new_avail = round(max(0.0, float(row.quantity) - float(row.reserved_quantity)), 6)
    return BatchActionOut(
        id=int(row.id),
        product_id=int(row.product_id),
        zone_id=int(row.zone_id),
        batch_code=row.batch_code,
        quantity=float(row.quantity),
        reserved_quantity=float(row.reserved_quantity),
        available_quantity=new_avail,
        expires_at=row.expires_at,
    )


@router.get("/movements", response_model=list[StockMovementOut])
def list_stock_movements(
    batch_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    session: Session = Depends(get_db_session),
) -> list[StockMovementOut]:
    mv_orm = getattr(repo_mod, "StockMovementORM", None)
    if mv_orm is None:
        return []

    batches = list(session.scalars(select(repo_mod.StockBatchORM)).all())
    batch_codes: dict[int, str] = {}
    for b in batches:
        bid = getattr(b, "id", None)
        if bid is not None:
            batch_codes[int(bid)] = str(getattr(b, "batch_code", "") or "")

    stmt = select(mv_orm).order_by(mv_orm.id.desc())
    if batch_id is not None:
        stmt = stmt.where(mv_orm.batch_id == batch_id)
    stmt = stmt.limit(limit)

    rows = list(session.scalars(stmt).all())
    return [
        StockMovementOut(
            id=int(r.id),
            batch_id=int(r.batch_id),
            batch_code=batch_codes.get(int(r.batch_id), ""),
            movement_type=str(r.movement_type),
            quantity=float(r.quantity),
            source_zone_id=int(r.source_zone_id) if r.source_zone_id is not None else None,
            target_zone_id=int(r.target_zone_id) if r.target_zone_id is not None else None,
            reason=str(r.reason or ""),
            created_at=r.created_at,
        )
        for r in rows
    ]