"""Impl?mentation SQLite des repositories pour la couche Infrastructure."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from n_logi_pro.domain.models import (
    MovementType,
    Product,
    StockBatch,
    StockMovement,
    StorageZone,
    Warehouse,
)
from n_logi_pro.infrastructure.repositories import (
    ProductRepository,
    StockBatchRepository,
    StockMovementRepository,
    StorageZoneRepository,
    WarehouseRepository,
)

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base d?clarative SQLAlchemy 2.0 pour la persistance SQLite."""


class WarehouseORM(Base):
    __tablename__ = "warehouses"

    id: Mapped[int | None] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    location: Mapped[str] = mapped_column(String(255), nullable=False, default="")

    zones: Mapped[list[StorageZoneORM]] = relationship(
        "StorageZoneORM", back_populates="warehouse", cascade="all, delete-orphan"
    )


class StorageZoneORM(Base):
    __tablename__ = "storage_zones"

    id: Mapped[int | None] = mapped_column(Integer, primary_key=True, autoincrement=True)
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(100), nullable=False)
    compatible_product_types_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    max_capacity_kg: Mapped[float | None] = mapped_column(Float, nullable=True)

    warehouse: Mapped[WarehouseORM] = relationship("WarehouseORM", back_populates="zones")


class ProductORM(Base):
    __tablename__ = "products"

    id: Mapped[int | None] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sku: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    product_type: Mapped[str] = mapped_column(String(100), nullable=False)
    unit: Mapped[str] = mapped_column(String(50), nullable=False, default="kg")


class StockBatchORM(Base):
    __tablename__ = "stock_batches"

    id: Mapped[int | None] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    zone_id: Mapped[int] = mapped_column(ForeignKey("storage_zones.id"), nullable=False)
    batch_code: Mapped[str] = mapped_column(String(100), nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reserved_quantity: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)


class StockMovementORM(Base):
    __tablename__ = "stock_movements"

    id: Mapped[int | None] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("stock_batches.id"), nullable=False)
    movement_type: Mapped[str] = mapped_column(String(50), nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    source_zone_id: Mapped[int | None] = mapped_column(ForeignKey("storage_zones.id"), nullable=True)
    target_zone_id: Mapped[int | None] = mapped_column(ForeignKey("storage_zones.id"), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


def _normalize_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _warehouse_to_domain(row: WarehouseORM) -> Warehouse:
    return Warehouse(id=row.id, name=row.name, location=row.location)


def _zone_to_domain(row: StorageZoneORM) -> StorageZone:
    types = json.loads(row.compatible_product_types_json or "[]")
    return StorageZone(
        id=row.id,
        warehouse_id=row.warehouse_id,
        code=row.code,
        compatible_product_types=list(types),
        max_capacity_kg=row.max_capacity_kg,
    )


def _product_to_domain(row: ProductORM) -> Product:
    return Product(
        id=row.id,
        sku=row.sku,
        name=row.name,
        product_type=row.product_type,
        unit=row.unit,
    )


def _batch_to_domain(row: StockBatchORM) -> StockBatch:
    return StockBatch(
        id=row.id,
        product_id=row.product_id,
        zone_id=row.zone_id,
        batch_code=row.batch_code,
        quantity=row.quantity,
        expires_at=_normalize_utc(row.expires_at),
        reserved_quantity=float(row.reserved_quantity or 0.0),
    )


def _movement_to_domain(row: StockMovementORM) -> StockMovement:
    return StockMovement(
        id=row.id,
        batch_id=row.batch_id,
        movement_type=MovementType(row.movement_type),
        quantity=row.quantity,
        source_zone_id=row.source_zone_id,
        target_zone_id=row.target_zone_id,
        reason=row.reason,
        created_at=row.created_at,
    )


class DatabaseManager:
    """G?re la connexion SQLite et l'initialisation du sch?ma."""

    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = (
            Path(db_path)
            if db_path
            else Path(__file__).resolve().parents[3] / "data" / "warehouse.db"
        )
        self._engine = None

    def get_engine(self):
        if self._engine is None:
            url = "sqlite:///:memory:" if str(self.db_path) == ":memory:" else f"sqlite:///{self.db_path}"
            if url != "sqlite:///:memory:":
                self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._engine = create_engine(
                url,
                echo=False,
                connect_args={"check_same_thread": False},
            )
        return self._engine

    def get_session_maker(self):
        return sessionmaker(bind=self.get_engine(), autoflush=False, autocommit=False)

    def init_database(self) -> None:
        engine = self.get_engine()
        Base.metadata.create_all(bind=engine)
        logger.info("Tables initialis?es dans %s", self.db_path)


class WarehouseRepositoryImpl(WarehouseRepository):
    def __init__(self, db_path: str | None = None) -> None:
        self.db_manager = DatabaseManager(db_path)
        self.session_maker = self.db_manager.get_session_maker()

    def get_by_id(self, warehouse_id: int) -> Warehouse | None:
        with self.session_maker() as session:
            row = session.get(WarehouseORM, warehouse_id)
            return _warehouse_to_domain(row) if row else None

    def get_by_name(self, name: str) -> Warehouse | None:
        with self.session_maker() as session:
            row = session.scalars(select(WarehouseORM).where(WarehouseORM.name == name)).first()
            return _warehouse_to_domain(row) if row else None

    def save(self, warehouse: Warehouse) -> Warehouse:
        with self.session_maker() as session:
            if warehouse.id is None:
                row = WarehouseORM(name=warehouse.name, location=warehouse.location)
                session.add(row)
                session.commit()
                session.refresh(row)
                warehouse.id = row.id
            else:
                row = session.get(WarehouseORM, warehouse.id)
                if row:
                    row.name = warehouse.name
                    row.location = warehouse.location
                else:
                    row = WarehouseORM(id=warehouse.id, name=warehouse.name, location=warehouse.location)
                    session.add(row)
                session.commit()
                session.refresh(row)
                warehouse.id = row.id
            return warehouse

    def delete(self, warehouse: Warehouse | int) -> bool:
        target_id = warehouse if isinstance(warehouse, int) else warehouse.id
        if target_id is None:
            return False
        with self.session_maker() as session:
            row = session.get(WarehouseORM, target_id)
            if not row:
                return False
            session.delete(row)
            session.commit()
            return True


class StorageZoneRepositoryImpl(StorageZoneRepository):
    def __init__(self, db_path: str | None = None) -> None:
        self.db_manager = DatabaseManager(db_path)
        self.session_maker = self.db_manager.get_session_maker()

    def get_by_id(self, zone_id: int) -> StorageZone | None:
        with self.session_maker() as session:
            row = session.get(StorageZoneORM, zone_id)
            return _zone_to_domain(row) if row else None

    def get_by_code(self, code: str, warehouse_id: int | None = None) -> StorageZone | None:
        with self.session_maker() as session:
            stmt = select(StorageZoneORM).where(StorageZoneORM.code == code)
            if warehouse_id is not None:
                stmt = stmt.where(StorageZoneORM.warehouse_id == warehouse_id)
            row = session.scalars(stmt).first()
            return _zone_to_domain(row) if row else None

    def save(self, zone: StorageZone) -> StorageZone:
        payload = json.dumps(zone.compatible_product_types)
        with self.session_maker() as session:
            if zone.id is None:
                row = StorageZoneORM(
                    warehouse_id=zone.warehouse_id,
                    code=zone.code,
                    compatible_product_types_json=payload,
                    max_capacity_kg=zone.max_capacity_kg,
                )
                session.add(row)
            else:
                row = session.get(StorageZoneORM, zone.id)
                if row:
                    row.warehouse_id = zone.warehouse_id
                    row.code = zone.code
                    row.compatible_product_types_json = payload
                    row.max_capacity_kg = zone.max_capacity_kg
                else:
                    row = StorageZoneORM(
                        id=zone.id,
                        warehouse_id=zone.warehouse_id,
                        code=zone.code,
                        compatible_product_types_json=payload,
                        max_capacity_kg=zone.max_capacity_kg,
                    )
                    session.add(row)
            session.commit()
            session.refresh(row)
            zone.id = row.id
            return zone

    def delete(self, zone: StorageZone | int) -> bool:
        target_id = zone if isinstance(zone, int) else zone.id
        if target_id is None:
            return False
        with self.session_maker() as session:
            row = session.get(StorageZoneORM, target_id)
            if not row:
                return False
            session.delete(row)
            session.commit()
            return True

    def list_by_warehouse(self, warehouse_id: int) -> list[StorageZone]:
        with self.session_maker() as session:
            stmt = (
                select(StorageZoneORM)
                .where(StorageZoneORM.warehouse_id == warehouse_id)
                .order_by(StorageZoneORM.id.asc())
            )
            rows = session.scalars(stmt).all()
            return [_zone_to_domain(r) for r in rows]


class ProductRepositoryImpl(ProductRepository):
    def __init__(self, db_path: str | None = None) -> None:
        self.db_manager = DatabaseManager(db_path)
        self.session_maker = self.db_manager.get_session_maker()

    def get_by_id(self, product_id: int) -> Product | None:
        with self.session_maker() as session:
            row = session.get(ProductORM, product_id)
            return _product_to_domain(row) if row else None

    def get_by_sku(self, sku: str) -> Product | None:
        with self.session_maker() as session:
            row = session.scalars(select(ProductORM).where(ProductORM.sku == sku)).first()
            return _product_to_domain(row) if row else None

    def save(self, product: Product) -> Product:
        with self.session_maker() as session:
            if product.id is None:
                row = ProductORM(
                    sku=product.sku,
                    name=product.name,
                    product_type=product.product_type,
                    unit=product.unit,
                )
                session.add(row)
            else:
                row = session.get(ProductORM, product.id)
                if row:
                    row.sku = product.sku
                    row.name = product.name
                    row.product_type = product.product_type
                    row.unit = product.unit
                else:
                    row = ProductORM(
                        id=product.id,
                        sku=product.sku,
                        name=product.name,
                        product_type=product.product_type,
                        unit=product.unit,
                    )
                    session.add(row)
            session.commit()
            session.refresh(row)
            product.id = row.id
            return product

    def delete(self, product: Product | int) -> bool:
        target_id = product if isinstance(product, int) else product.id
        if target_id is None:
            return False
        with self.session_maker() as session:
            row = session.get(ProductORM, target_id)
            if not row:
                return False
            session.delete(row)
            session.commit()
            return True


class StockBatchRepositoryImpl(StockBatchRepository):
    def __init__(self, db_path: str | None = None) -> None:
        self.db_manager = DatabaseManager(db_path)
        self.session_maker = self.db_manager.get_session_maker()

    def get_by_id(self, batch_id: int) -> StockBatch | None:
        with self.session_maker() as session:
            row = session.get(StockBatchORM, batch_id)
            return _batch_to_domain(row) if row else None

    def save(self, batch: StockBatch) -> StockBatch:
        exp_utc = _normalize_utc(batch.expires_at)
        with self.session_maker() as session:
            if batch.id is None:
                row = StockBatchORM(
                    product_id=batch.product_id,
                    zone_id=batch.zone_id,
                    batch_code=batch.batch_code,
                    quantity=batch.quantity,
                    expires_at=exp_utc,
                    reserved_quantity=float(batch.reserved_quantity),
                )
                session.add(row)
            else:
                row = session.get(StockBatchORM, batch.id)
                if row:
                    row.product_id = batch.product_id
                    row.zone_id = batch.zone_id
                    row.batch_code = batch.batch_code
                    row.quantity = batch.quantity
                    row.expires_at = exp_utc
                    row.reserved_quantity = float(batch.reserved_quantity)
                else:
                    row = StockBatchORM(
                        id=batch.id,
                        product_id=batch.product_id,
                        zone_id=batch.zone_id,
                        batch_code=batch.batch_code,
                        quantity=batch.quantity,
                        expires_at=exp_utc,
                    )
                    session.add(row)
            session.commit()
            session.refresh(row)
            batch.id = row.id
            batch.expires_at = _normalize_utc(row.expires_at)
            return batch

    def delete(self, batch: StockBatch | int) -> bool:
        target_id = batch if isinstance(batch, int) else batch.id
        if target_id is None:
            return False
        with self.session_maker() as session:
            row = session.get(StockBatchORM, target_id)
            if not row:
                return False
            session.delete(row)
            session.commit()
            return True

    def list_by_zone(self, zone_id: int) -> list[StockBatch]:
        with self.session_maker() as session:
            rows = session.scalars(
                select(StockBatchORM).where(StockBatchORM.zone_id == zone_id)
            ).all()
            return [_batch_to_domain(r) for r in rows]

    def list_by_product(self, product_id: int) -> list[StockBatch]:
        with self.session_maker() as session:
            stmt = (
                select(StockBatchORM)
                .where(StockBatchORM.product_id == product_id)
                .order_by(StockBatchORM.id.asc())
            )
            rows = session.scalars(stmt).all()
            return [_batch_to_domain(r) for r in rows]

    def get_zone_load_kg(self, zone_id: int) -> float:
        batches = self.list_by_zone(zone_id)
        return float(sum(b.quantity for b in batches))


    def list_filtered(
        self,
        zone_id: int | None = None,
        product_id: int | None = None,
        exclude_expired: bool = False,
        reference_time: datetime | None = None,
    ) -> list[StockBatch]:
        with self.session_maker() as session:
            stmt = select(StockBatchORM)
            if zone_id is not None:
                stmt = stmt.where(StockBatchORM.zone_id == zone_id)
            if product_id is not None:
                stmt = stmt.where(StockBatchORM.product_id == product_id)
            stmt = stmt.order_by(StockBatchORM.id.asc())
            batches = [_batch_to_domain(r) for r in session.scalars(stmt).all()]

        if not exclude_expired:
            return batches

        now = _normalize_utc(reference_time) or datetime.now(timezone.utc)
        filtered: list[StockBatch] = []
        for b in batches:
            exp = _normalize_utc(b.expires_at)
            if exp is not None and exp <= now:
                continue
            filtered.append(b)
        return filtered

    def list_expiring_or_expired(
        self, within_days: int = 7, reference_time: datetime | None = None
    ) -> list[StockBatch]:
        if within_days < 0:
            raise ValueError("within_days doit ?tre sup?rieur ou ?gal ? z?ro.")
        now = _normalize_utc(reference_time) or datetime.now(timezone.utc)
        cutoff = now + timedelta(days=within_days)
        with self.session_maker() as session:
            stmt = (
                select(StockBatchORM)
                .where(
                    StockBatchORM.expires_at.is_not(None),
                    StockBatchORM.expires_at <= cutoff,
                )
                .order_by(StockBatchORM.expires_at.asc(), StockBatchORM.id.asc())
            )
            rows = session.scalars(stmt).all()
            return [_batch_to_domain(r) for r in rows]


class StockMovementRepositoryImpl(StockMovementRepository):
    def __init__(self, db_path: str | None = None) -> None:
        self.db_manager = DatabaseManager(db_path)
        self.session_maker = self.db_manager.get_session_maker()

    def get_by_id(self, movement_id: int) -> StockMovement | None:
        with self.session_maker() as session:
            row = session.get(StockMovementORM, movement_id)
            return _movement_to_domain(row) if row else None

    def save(self, movement: StockMovement) -> StockMovement:
        m_type = movement.movement_type.value if isinstance(movement.movement_type, MovementType) else str(movement.movement_type)
        with self.session_maker() as session:
            if movement.id is None:
                row = StockMovementORM(
                    batch_id=movement.batch_id,
                    movement_type=m_type,
                    quantity=movement.quantity,
                    source_zone_id=movement.source_zone_id,
                    target_zone_id=movement.target_zone_id,
                    reason=movement.reason,
                    created_at=movement.created_at,
                )
                session.add(row)
            else:
                row = session.get(StockMovementORM, movement.id)
                if row:
                    row.batch_id = movement.batch_id
                    row.movement_type = m_type
                    row.quantity = movement.quantity
                    row.source_zone_id = movement.source_zone_id
                    row.target_zone_id = movement.target_zone_id
                    row.reason = movement.reason
                else:
                    row = StockMovementORM(
                        id=movement.id,
                        batch_id=movement.batch_id,
                        movement_type=m_type,
                        quantity=movement.quantity,
                        source_zone_id=movement.source_zone_id,
                        target_zone_id=movement.target_zone_id,
                        reason=movement.reason,
                        created_at=movement.created_at,
                    )
                    session.add(row)
            session.commit()
            session.refresh(row)
            movement.id = row.id
            return movement

    def delete(self, movement: StockMovement | int) -> bool:
        target_id = movement if isinstance(movement, int) else movement.id
        if target_id is None:
            return False
        with self.session_maker() as session:
            row = session.get(StockMovementORM, target_id)
            if not row:
                return False
            session.delete(row)
            session.commit()
            return True

    def list_by_batch(
        self, batch_id: int, movement_type: MovementType | None = None
    ) -> list[StockMovement]:
        with self.session_maker() as session:
            stmt = select(StockMovementORM).where(StockMovementORM.batch_id == batch_id)
            if movement_type is not None:
                m_type_val = (
                    movement_type.value
                    if isinstance(movement_type, MovementType)
                    else str(movement_type)
                )
                stmt = stmt.where(StockMovementORM.movement_type == m_type_val)
            stmt = stmt.order_by(StockMovementORM.created_at.asc(), StockMovementORM.id.asc())
            rows = session.scalars(stmt).all()
            return [_movement_to_domain(r) for r in rows]


__all__ = [
    "Base",
    "DatabaseManager",
    "WarehouseRepositoryImpl",
    "StorageZoneRepositoryImpl",
    "ProductRepositoryImpl",
    "StockBatchRepositoryImpl",
    "StockMovementRepositoryImpl",
]
