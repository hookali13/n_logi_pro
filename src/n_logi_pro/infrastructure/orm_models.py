from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from n_logi_pro.domain.models import MovementType


class Base(DeclarativeBase):
    pass


class WarehouseORM(Base):
    __tablename__ = "warehouses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    location: Mapped[str] = mapped_column(String(255), default="", nullable=False)

    zones: Mapped[list[StorageZoneORM]] = relationship(
        back_populates="warehouse",
        cascade="all, delete-orphan",
    )


class StorageZoneORM(Base):
    __tablename__ = "storage_zones"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    warehouse_id: Mapped[int] = mapped_column(
        ForeignKey("warehouses.id", ondelete="CASCADE"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    compatible_product_types: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    max_capacity_kg: Mapped[float | None] = mapped_column(Float, nullable=True)

    warehouse: Mapped[WarehouseORM] = relationship(back_populates="zones")
    batches: Mapped[list[StockBatchORM]] = relationship(back_populates="zone")


class ProductORM(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sku: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    product_type: Mapped[str] = mapped_column(String(64), nullable=False)
    unit: Mapped[str] = mapped_column(String(24), default="kg", nullable=False)

    batches: Mapped[list[StockBatchORM]] = relationship(back_populates="product")


class StockBatchORM(Base):
    __tablename__ = "stock_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    zone_id: Mapped[int] = mapped_column(
        ForeignKey("storage_zones.id", ondelete="RESTRICT"),
        nullable=False,
    )
    batch_code: Mapped[str] = mapped_column(String(64), nullable=False)
    quantity: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    product: Mapped[ProductORM] = relationship(back_populates="batches")
    zone: Mapped[StorageZoneORM] = relationship(back_populates="batches")
    movements: Mapped[list[StockMovementORM]] = relationship(back_populates="batch")


class StockMovementORM(Base):
    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("stock_batches.id", ondelete="RESTRICT"),
        nullable=False,
    )
    movement_type: Mapped[MovementType] = mapped_column(
        Enum(MovementType, native_enum=False),
        nullable=False,
    )
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    source_zone_id: Mapped[int | None] = mapped_column(
        ForeignKey("storage_zones.id", ondelete="SET NULL"),
        nullable=True,
    )
    target_zone_id: Mapped[int | None] = mapped_column(
        ForeignKey("storage_zones.id", ondelete="SET NULL"),
        nullable=True,
    )
    reason: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    batch: Mapped[StockBatchORM] = relationship(back_populates="movements")
    source_zone: Mapped[StorageZoneORM | None] = relationship(
        foreign_keys="[StockMovementORM.source_zone_id]",
    )
    target_zone: Mapped[StorageZoneORM | None] = relationship(
        foreign_keys="[StockMovementORM.target_zone_id]",
    )
