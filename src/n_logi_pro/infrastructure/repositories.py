from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from n_logi_pro.domain.models import (
    MovementType,
    Product,
    StockBatch,
    StockMovement,
    StorageZone,
    Warehouse,
)
from n_logi_pro.infrastructure.orm_models import (
    ProductORM,
    StockBatchORM,
    StockMovementORM,
    StorageZoneORM,
    WarehouseORM,
)


class WarehouseRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, warehouse: Warehouse) -> Warehouse:
        orm = WarehouseORM(name=warehouse.name, location=warehouse.location)
        self.session.add(orm)
        self.session.flush()
        warehouse.id = orm.id
        return warehouse

    def get(self, warehouse_id: int) -> Warehouse | None:
        orm = self.session.get(WarehouseORM, warehouse_id)
        if orm is None:
            return None
        return Warehouse(id=orm.id, name=orm.name, location=orm.location)


class StorageZoneRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, zone: StorageZone) -> StorageZone:
        orm = StorageZoneORM(
            warehouse_id=zone.warehouse_id,
            code=zone.code,
            compatible_product_types=list(zone.compatible_product_types),
            max_capacity_kg=zone.max_capacity_kg,
        )
        self.session.add(orm)
        self.session.flush()
        zone.id = orm.id
        return zone

    def get(self, zone_id: int) -> StorageZone | None:
        orm = self.session.get(StorageZoneORM, zone_id)
        if orm is None:
            return None
        return StorageZone(
            id=orm.id,
            warehouse_id=orm.warehouse_id,
            code=orm.code,
            compatible_product_types=list(orm.compatible_product_types),
            max_capacity_kg=orm.max_capacity_kg,
        )


class ProductRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, product: Product) -> Product:
        orm = ProductORM(
            sku=product.sku,
            name=product.name,
            product_type=product.product_type,
            unit=product.unit,
        )
        self.session.add(orm)
        self.session.flush()
        product.id = orm.id
        return product

    def get_by_sku(self, sku: str) -> Product | None:
        stmt = select(ProductORM).where(ProductORM.sku == sku)
        orm = self.session.scalar(stmt)
        if orm is None:
            return None
        return Product(
            id=orm.id,
            sku=orm.sku,
            name=orm.name,
            product_type=orm.product_type,
            unit=orm.unit,
        )


class StockBatchRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, batch: StockBatch) -> StockBatch:
        orm = StockBatchORM(
            product_id=batch.product_id,
            zone_id=batch.zone_id,
            batch_code=batch.batch_code,
            quantity=batch.quantity,
        )
        self.session.add(orm)
        self.session.flush()
        batch.id = orm.id
        return batch

    def get(self, batch_id: int) -> StockBatch | None:
        orm = self.session.get(StockBatchORM, batch_id)
        if orm is None:
            return None
        return StockBatch(
            id=orm.id,
            product_id=orm.product_id,
            zone_id=orm.zone_id,
            batch_code=orm.batch_code,
            quantity=orm.quantity,
        )


class StockMovementRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, movement: StockMovement) -> StockMovement:
        movement_enum = (
            movement.movement_type
            if isinstance(movement.movement_type, MovementType)
            else MovementType(movement.movement_type)
        )
        orm = StockMovementORM(
            batch_id=movement.batch_id,
            movement_type=movement_enum,
            quantity=movement.quantity,
            source_zone_id=movement.source_zone_id,
            target_zone_id=movement.target_zone_id,
            reason=movement.reason,
            created_at=movement.created_at,
        )
        self.session.add(orm)
        self.session.flush()
        movement.id = orm.id
        return movement

    def list_by_batch(self, batch_id: int) -> list[StockMovement]:
        stmt = select(StockMovementORM).where(StockMovementORM.batch_id == batch_id)
        rows = self.session.scalars(stmt).all()
        return [
            StockMovement(
                id=row.id,
                batch_id=row.batch_id,
                movement_type=row.movement_type,
                quantity=row.quantity,
                source_zone_id=row.source_zone_id,
                target_zone_id=row.target_zone_id,
                reason=row.reason,
                created_at=row.created_at,
            )
            for row in rows
        ]
