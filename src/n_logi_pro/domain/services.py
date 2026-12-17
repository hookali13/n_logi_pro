from __future__ import annotations
import inspect
"""Services m?tier de gestion des lots et des mouvements de stock."""


from dataclasses import dataclass
import json
import io
import csv
from sqlalchemy import select
from datetime import datetime, timedelta, timezone
from typing import Any

from n_logi_pro.domain.exceptions import (
    CapacityExceededError,
    ExpiredBatchError,
    IncompatibleZoneError,
    InsufficientStockError,
)
from n_logi_pro.domain.models import (
    MovementType,
    Product,
    StockBatch,
    StockMovement,
    StorageZone,
)
from n_logi_pro.domain.schemas import (
    AdjustmentMovementCommand,
    InboundMovementCommand,
    OutboundMovementCommand,
    TransferMovementCommand,
)
from n_logi_pro.infrastructure.repositories import (
    ProductRepository,
    StockBatchRepository,
    StockMovementRepository,
    StorageZoneRepository,
    WarehouseRepository,
)


@dataclass
class StockService:
    """Applique les r?gles m?tier d'inventaire sur les lots et mouvements."""

    warehouse_repo: WarehouseRepository
    zone_repo: StorageZoneRepository
    product_repo: ProductRepository
    batch_repo: StockBatchRepository
    movement_repo: StockMovementRepository

    def _get_batch_or_raise(self, batch_id: int) -> StockBatch:
        batch = self.batch_repo.get_by_id(batch_id)
        if batch is None:
            raise ValueError(f"Lot introuvable (id={batch_id}).")
        return batch

    def _get_product_or_raise(self, product_id: int) -> Product:
        product = self.product_repo.get_by_id(product_id)
        if product is None:
            raise ValueError(f"Produit introuvable (id={product_id}).")
        return product

    def _get_zone_or_raise(self, zone_id: int) -> StorageZone:
        zone = self.zone_repo.get_by_id(zone_id)
        if zone is None:
            raise ValueError(f"Zone de stockage introuvable (id={zone_id}).")
        return zone

    @staticmethod
    def _ensure_batch_not_expired(
        batch: StockBatch, reference_time: datetime | None = None
    ) -> None:
        if batch.expires_at is None:
            return
        now = reference_time if reference_time is not None else datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        else:
            now = now.astimezone(timezone.utc)
        exp = batch.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        else:
            exp = exp.astimezone(timezone.utc)
        if exp <= now:
            raise ExpiredBatchError(
                f"Le lot '{batch.batch_code}' est expir? (date d'expiration : {exp.isoformat()})."
            )

    @staticmethod
    def _ensure_zone_compatible(product: Product, zone: StorageZone) -> None:
        if zone.compatible_product_types and product.product_type not in zone.compatible_product_types:
            raise IncompatibleZoneError(
                f"Le type produit '{product.product_type}' n'est pas compatible avec la zone '{zone.code}'."
            )

    def get_batch_movement_history(
        self, batch_id: int, movement_type: MovementType | None = None
    ) -> list[StockMovement]:
        self._get_batch_or_raise(batch_id)
        if hasattr(self.movement_repo, "list_by_batch"):
            try:
                return list(
                    self.movement_repo.list_by_batch(batch_id, movement_type=movement_type)
                )
            except TypeError:
                items = list(self.movement_repo.list_by_batch(batch_id))
                if movement_type is None:
                    return items
                target_val = (
                    movement_type.value
                    if isinstance(movement_type, MovementType)
                    else str(movement_type)
                )
                return [m for m in items if m.movement_type.value == target_val]
        return []

    def list_expiring_or_expired_batches(
        self, within_days: int = 7, reference_time: datetime | None = None
    ) -> list[StockBatch]:
        if within_days < 0:
            raise ValueError("within_days doit ?tre sup?rieur ou ?gal ? z?ro.")
        if hasattr(self.batch_repo, "list_expiring_or_expired"):
            return list(
                self.batch_repo.list_expiring_or_expired(
                    within_days=within_days, reference_time=reference_time
                )
            )
        now = reference_time if reference_time is not None else datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        else:
            now = now.astimezone(timezone.utc)
        cutoff = now + timedelta(days=within_days)
        if hasattr(self.batch_repo, "list_all"):
            result: list[StockBatch] = []
            for b in self.batch_repo.list_all():
                if b.expires_at is None:
                    continue
                exp = b.expires_at
                exp = exp.replace(tzinfo=timezone.utc) if exp.tzinfo is None else exp.astimezone(timezone.utc)
                if exp <= cutoff:
                    result.append(b)
            return sorted(result, key=lambda item: (item.expires_at, item.id or 0))
        return []

    def list_batches_by_product(self, product_id: int) -> list[StockBatch]:
        self._get_product_or_raise(product_id)
        if hasattr(self.batch_repo, "list_by_product"):
            return list(self.batch_repo.list_by_product(product_id))
        if hasattr(self.batch_repo, "list_all"):
            return [b for b in self.batch_repo.list_all() if b.product_id == product_id]
        return []

    def get_total_stock_by_product(
        self,
        product_id: int,
        exclude_expired: bool = False,
        reference_time: datetime | None = None,
    ) -> float:
        batches = self.list_batches_by_product(product_id)
        if not batches:
            return 0.0
        if not exclude_expired:
            return float(sum(b.quantity for b in batches))

        now = reference_time if reference_time is not None else datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        else:
            now = now.astimezone(timezone.utc)

        total = 0.0
        for batch in batches:
            if batch.expires_at is not None:
                exp = batch.expires_at
                exp = exp.replace(tzinfo=timezone.utc) if exp.tzinfo is None else exp.astimezone(timezone.utc)
                if exp <= now:
                    continue
            total += batch.quantity
        return float(total)

    def get_warehouse_inventory_summary(
        self,
        warehouse_id: int,
        within_days: int = 7,
        reference_time: datetime | None = None,
    ) -> dict[str, object]:
        if within_days < 0:
            raise ValueError("within_days doit ?tre sup?rieur ou ?gal ? z?ro.")

        warehouse = self.warehouse_repo.get_by_id(warehouse_id)
        if warehouse is None:
            raise ValueError(f"Entrep?t introuvable (id={warehouse_id}).")

        now = reference_time if reference_time is not None else datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        else:
            now = now.astimezone(timezone.utc)
        cutoff = now + timedelta(days=within_days)

        zones = []
        if hasattr(self.zone_repo, "list_by_warehouse"):
            zones = list(self.zone_repo.list_by_warehouse(warehouse_id))
        if not zones and hasattr(self.zone_repo, "list_all"):
            zones = [z for z in self.zone_repo.list_all() if z.warehouse_id == warehouse_id]
        if not zones and hasattr(self.zone_repo, "session_maker"):
            from n_logi_pro.infrastructure.repositories_sqlite import StorageZoneORM, _zone_to_domain
            with self.zone_repo.session_maker() as session:
                rows = session.scalars(
                    select(StorageZoneORM).where(StorageZoneORM.warehouse_id == warehouse_id)
                ).all()
                zones = [_zone_to_domain(r) for r in rows]

        zone_summaries: list[dict[str, object]] = []
        zone_ids: set[int] = set()
        total_load_kg = 0.0
        total_capacity_kg = 0.0
        has_capacity_limit = False

        for zone in zones:
            if zone.id is not None:
                zone_ids.add(zone.id)
                batches = (
                    list(self.batch_repo.list_by_zone(zone.id))
                    if hasattr(self.batch_repo, "list_by_zone")
                    else []
                )
                used_load = self.get_zone_load_kg(zone.id)
            else:
                batches = []
                used_load = 0.0

            total_load_kg += used_load
            remaining_capacity: float | None = None
            utilization_ratio: float | None = None
            if zone.max_capacity_kg is not None:
                has_capacity_limit = True
                total_capacity_kg += float(zone.max_capacity_kg)
                remaining_capacity = float(zone.max_capacity_kg - used_load)
                if zone.max_capacity_kg > 0:
                    utilization_ratio = float(used_load / zone.max_capacity_kg)

            zone_summaries.append(
                {
                    "zone_id": zone.id,
                    "code": zone.code,
                    "compatible_product_types": list(zone.compatible_product_types),
                    "max_capacity_kg": zone.max_capacity_kg,
                    "used_load_kg": float(used_load),
                    "remaining_capacity_kg": remaining_capacity,
                    "utilization_ratio": utilization_ratio,
                    "batch_count": len(batches),
                }
            )

        all_alert_batches = self.list_expiring_or_expired_batches(
            within_days=within_days, reference_time=now
        )
        warehouse_alert_batches: list[dict[str, object]] = []
        for batch in all_alert_batches:
            if batch.zone_id not in zone_ids or batch.expires_at is None:
                continue
            exp = batch.expires_at
            exp = exp.replace(tzinfo=timezone.utc) if exp.tzinfo is None else exp.astimezone(timezone.utc)
            if exp <= cutoff:
                warehouse_alert_batches.append(
                    {
                        "batch_id": batch.id,
                        "batch_code": batch.batch_code,
                        "product_id": batch.product_id,
                        "zone_id": batch.zone_id,
                        "quantity": float(batch.quantity),
                        "expires_at": exp,
                        "is_expired": exp <= now,
                    }
                )

        return {
            "warehouse_id": warehouse.id,
            "warehouse_name": warehouse.name,
            "location": warehouse.location,
            "within_days": within_days,
            "total_load_kg": float(total_load_kg),
            "total_capacity_kg": float(total_capacity_kg) if has_capacity_limit else None,
            "expired_or_expiring_batch_count": len(warehouse_alert_batches),
            "expired_or_expiring_batches": warehouse_alert_batches,
            "zones": zone_summaries,
        }

    def find_batches(
        self,
        zone_id: int | None = None,
        product_id: int | None = None,
        exclude_expired: bool = False,
        reference_time: datetime | None = None,
    ) -> list[StockBatch]:
        if zone_id is not None:
            self._get_zone_or_raise(zone_id)
        if product_id is not None:
            self._get_product_or_raise(product_id)

        if hasattr(self.batch_repo, "list_filtered"):
            return list(
                self.batch_repo.list_filtered(
                    zone_id=zone_id,
                    product_id=product_id,
                    exclude_expired=exclude_expired,
                    reference_time=reference_time,
                )
            )
        return []

    def reserve_stock(self, batch_id: int, quantity: float) -> StockBatch:
        if quantity <= 0:
            raise ValueError("La quantit? ? r?server doit ?tre strictement positive.")
        batch = self._get_batch_or_raise(batch_id)
        self._ensure_batch_not_expired(batch)
        if quantity > batch.available_quantity:
            raise InsufficientStockError(
                f"Stock disponible insuffisant sur le lot '{batch.batch_code}' "
                f"({batch.available_quantity} disponible, {quantity} demand?)."
            )
        batch.reserved_quantity = float(batch.reserved_quantity) + float(quantity)
        return self.batch_repo.save(batch)

    def release_stock(self, batch_id: int, quantity: float) -> StockBatch:
        if quantity <= 0:
            raise ValueError("La quantit? ? lib?rer doit ?tre strictement positive.")
        batch = self._get_batch_or_raise(batch_id)
        if quantity > batch.reserved_quantity:
            raise ValueError(
                f"Impossible de lib?rer {quantity} sur le lot '{batch.batch_code}' "
                f"(r?serv? : {batch.reserved_quantity})."
            )
        batch.reserved_quantity = float(batch.reserved_quantity) - float(quantity)
        return self.batch_repo.save(batch)

    def format_warehouse_inventory_report(
        self,
        warehouse_id: int,
        within_days: int = 7,
        reference_time: datetime | None = None,
    ) -> str:
        summary = self.get_warehouse_inventory_summary(
            warehouse_id=warehouse_id,
            within_days=within_days,
            reference_time=reference_time,
        )

        total_load = float(summary["total_load_kg"])
        total_cap = summary["total_capacity_kg"]
        cap_str = f"{float(total_cap):.1f} kg" if total_cap is not None else "Illimit?e"

        lines: list[str] = [
            f"=== Rapport d'inventaire : {summary['warehouse_name']} (ID {summary['warehouse_id']}) ===",
            f"Localisation : {summary['location'] or '-'}",
            f"Charge totale : {total_load:.1f} kg | Capacit? totale : {cap_str} | Horizon alertes : {within_days} j",
            "",
            "--- Synth?se par zone ---",
        ]

        zones = list(summary["zones"])
        if not zones:
            lines.append("Aucune zone enregistr?e pour cet entrep?t.")
        else:
            headers = ["Zone", "Lots", "Charge (kg)", "Capacit? (kg)", "Reste (kg)", "Occup. (%)"]
            rows: list[list[str]] = []
            for z in zones:
                max_c = z["max_capacity_kg"]
                rem_c = z["remaining_capacity_kg"]
                ratio = z["utilization_ratio"]
                rows.append(
                    [
                        str(z["code"]),
                        str(z["batch_count"]),
                        f"{float(z['used_load_kg']):.1f}",
                        f"{float(max_c):.1f}" if max_c is not None else "-",
                        f"{float(rem_c):.1f}" if rem_c is not None else "-",
                        f"{float(ratio) * 100:.1f}%" if ratio is not None else "-",
                    ]
                )

            widths = [
                max(len(headers[i]), max(len(r[i]) for r in rows))
                for i in range(len(headers))
            ]

            def _fmt_row(cols: list[str]) -> str:
                return "| " + " | ".join(cols[i].ljust(widths[i]) for i in range(len(headers))) + " |"

            sep = "+-" + "-+-".join("-" * w for w in widths) + "-+"
            lines.extend([sep, _fmt_row(headers), sep])
            for r in rows:
                lines.append(_fmt_row(r))
            lines.append(sep)

        alert_batches = list(summary["expired_or_expiring_batches"])
        lines.extend(["", f"--- Lots expir?s ou ?ch?ance <= {within_days} j ({len(alert_batches)}) ---"])
        if not alert_batches:
            lines.append("Aucun lot expir? ou proche de l'expiration.")
        else:
            for item in alert_batches:
                statut = "EXPIR?" if item["is_expired"] else "PROCHE ?CH?ANCE"
                exp_dt = item["expires_at"]
                exp_iso = exp_dt.strftime("%Y-%m-%d %H:%M UTC") if hasattr(exp_dt, "strftime") else str(exp_dt)
                lines.append(
                    f"- [{statut}] Lot {item['batch_code']} (zone {item['zone_id']}) : "
                    f"{float(item['quantity']):.1f} | Expire : {exp_iso}"
                )

        return "\n".join(lines)

    def plan_outbound_allocation(
        self,
        product_id: int,
        quantity: float,
        strategy: str = "fefo",
        zone_id: int | None = None,
        use_available_only: bool = True,
        reference_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        if quantity <= 0:
            raise ValueError("La quantit? ? allouer doit ?tre strictement positive.")
        normalized_strategy = strategy.strip().lower()
        if normalized_strategy not in {"fefo", "fifo"}:
            raise ValueError("Strat?gie d'allocation invalide : utiliser 'fefo' ou 'fifo'.")

        self._get_product_or_raise(product_id)
        if zone_id is not None:
            self._get_zone_or_raise(zone_id)

        now = reference_time if reference_time is not None else datetime.now(timezone.utc)
        now = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)

        candidates = self.find_batches(
            zone_id=zone_id,
            product_id=product_id,
            exclude_expired=True,
            reference_time=now,
        )

        eligible: list[tuple[StockBatch, float, datetime | None]] = []
        for batch in candidates:
            if batch.id is None:
                continue
            avail = float(batch.available_quantity) if use_available_only else float(batch.quantity)
            if avail <= 0:
                continue
            exp_utc: datetime | None = None
            if batch.expires_at is not None:
                exp_utc = (
                    batch.expires_at.replace(tzinfo=timezone.utc)
                    if batch.expires_at.tzinfo is None
                    else batch.expires_at.astimezone(timezone.utc)
                )
            eligible.append((batch, avail, exp_utc))

        if normalized_strategy == "fefo":
            eligible.sort(
                key=lambda item: (
                    item[2] is None,
                    item[2] if item[2] is not None else datetime.max.replace(tzinfo=timezone.utc),
                    item[0].id or 0,
                )
            )
        else:
            eligible.sort(key=lambda item: item[0].id or 0)

        remaining = float(quantity)
        plan: list[dict[str, object]] = []
        for batch, avail, exp_utc in eligible:
            if remaining <= 0:
                break
            take = min(remaining, avail)
            plan.append(
                {
                    "batch_id": batch.id,
                    "batch_code": batch.batch_code,
                    "zone_id": batch.zone_id,
                    "allocated_quantity": float(take),
                    "expires_at": exp_utc,
                    "strategy": normalized_strategy,
                }
            )
            remaining -= take

        if remaining > 1e-9:
            raise InsufficientStockError(
                f"Stock ?ligible insuffisant pour allouer {quantity} sur le produit {product_id} "
                f"(manque {remaining:.4f})."
            )
        return plan

    def consume_outbound_allocation(
        self,
        product_id: int,
        quantity: float,
        strategy: str = "fefo",
        zone_id: int | None = None,
        reason: str = "Sortie planifi?e",
        use_available_only: bool = True,
        reference_time: datetime | None = None,
    ) -> list[tuple[StockBatch, StockMovement]]:
        plan = self.plan_outbound_allocation(
            product_id=product_id,
            quantity=quantity,
            strategy=strategy,
            zone_id=zone_id,
            use_available_only=use_available_only,
            reference_time=reference_time,
        )
        results: list[tuple[StockBatch, StockMovement]] = []
        for step in plan:
            b_id = int(step["batch_id"])
            qty = float(step["allocated_quantity"])
            updated_batch, mvt = self.record_outbound(
                batch_id=b_id,
                quantity=qty,
                reason=f"{reason} [{strategy.upper()}]",
            )
            results.append((updated_batch, mvt))
        return results

    def audit_warehouse_compliance(
        self,
        warehouse_id: int,
        high_utilization_threshold: float = 0.9,
        reference_time: datetime | None = None,
    ) -> dict[str, object]:
        if not (0.0 < high_utilization_threshold <= 1.0):
            raise ValueError("high_utilization_threshold doit ?tre dans ]0.0, 1.0].")

        summary = self.get_warehouse_inventory_summary(
            warehouse_id=warehouse_id,
            within_days=0,
            reference_time=reference_time,
        )
        zone_ids = {
            int(z["zone_id"])
            for z in summary["zones"]
            if z["zone_id"] is not None
        }

        saturated_zones: list[dict[str, object]] = []
        for z in summary["zones"]:
            ratio = z["utilization_ratio"]
            if ratio is not None and float(ratio) >= high_utilization_threshold:
                saturated_zones.append(
                    {
                        "zone_id": z["zone_id"],
                        "code": z["code"],
                        "used_load_kg": float(z["used_load_kg"]),
                        "max_capacity_kg": float(z["max_capacity_kg"]),
                        "utilization_ratio": float(ratio),
                    }
                )

        over_reserved_batches: list[dict[str, object]] = []
        negative_stock_batches: list[dict[str, object]] = []
        if hasattr(self.batch_repo, "list_all"):
            for batch in self.batch_repo.list_all():
                if batch.zone_id not in zone_ids:
                    continue
                if float(batch.quantity) < 0:
                    negative_stock_batches.append(
                        {
                            "batch_id": batch.id,
                            "batch_code": batch.batch_code,
                            "zone_id": batch.zone_id,
                            "quantity": float(batch.quantity),
                        }
                    )
                if float(batch.reserved_quantity) > float(batch.quantity):
                    over_reserved_batches.append(
                        {
                            "batch_id": batch.id,
                            "batch_code": batch.batch_code,
                            "zone_id": batch.zone_id,
                            "quantity": float(batch.quantity),
                            "reserved_quantity": float(batch.reserved_quantity),
                        }
                    )

        expired_batches = [
            b for b in summary["expired_or_expiring_batches"] if bool(b["is_expired"])
        ]
        is_compliant = (
            len(expired_batches) == 0
            and len(saturated_zones) == 0
            and len(over_reserved_batches) == 0
            and len(negative_stock_batches) == 0
        )

        return {
            "warehouse_id": summary["warehouse_id"],
            "warehouse_name": summary["warehouse_name"],
            "is_compliant": is_compliant,
            "high_utilization_threshold": high_utilization_threshold,
            "expired_batch_count": len(expired_batches),
            "expired_batches": expired_batches,
            "saturated_zones": saturated_zones,
            "over_reserved_batches": over_reserved_batches,
            "negative_stock_batches": negative_stock_batches,
        }

    def export_warehouse_summary_json(
        self,
        warehouse_id: int,
        within_days: int = 7,
        reference_time: datetime | None = None,
    ) -> str:
        summary = self.get_warehouse_inventory_summary(
            warehouse_id=warehouse_id,
            within_days=within_days,
            reference_time=reference_time,
        )

        def _json_default(obj: object) -> object:
            if isinstance(obj, datetime):
                dt = obj.replace(tzinfo=timezone.utc) if obj.tzinfo is None else obj.astimezone(timezone.utc)
                return dt.isoformat()
            raise TypeError(f"Type non s?rialisable en JSON : {type(obj).__name__}")

        return json.dumps(summary, ensure_ascii=False, indent=2, default=_json_default)

    def export_batch_movements_csv(
        self,
        batch_id: int,
        movement_type: MovementType | None = None,
    ) -> str:
        history = self.get_batch_movement_history(batch_id=batch_id, movement_type=movement_type)
        buf = io.StringIO()
        fieldnames = [
            "id",
            "batch_id",
            "movement_type",
            "quantity",
            "source_zone_id",
            "target_zone_id",
            "reason",
            "created_at",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for m in history:
            created_str = m.created_at.isoformat() if m.created_at is not None else ""
            writer.writerow(
                {
                    "id": m.id if m.id is not None else "",
                    "batch_id": m.batch_id,
                    "movement_type": m.movement_type.value,
                    "quantity": m.quantity,
                    "source_zone_id": m.source_zone_id if m.source_zone_id is not None else "",
                    "target_zone_id": m.target_zone_id if m.target_zone_id is not None else "",
                    "reason": m.reason or "",
                    "created_at": created_str,
                }
            )
        return buf.getvalue()

    def check_low_stock_alerts(
        self,
        reorder_thresholds: dict[int, float] | None = None,
        default_threshold: float = 0.0,
        zone_id: int | None = None,
        exclude_expired: bool = True,
        use_available_only: bool = True,
        reference_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        if default_threshold < 0:
            raise ValueError("default_threshold doit ?tre sup?rieur ou ?gal ? z?ro.")

        normalized_thresholds: dict[int, float] = {}
        if reorder_thresholds:
            for pid, thresh in reorder_thresholds.items():
                if thresh < 0:
                    raise ValueError(
                        f"Le seuil de r?approvisionnement pour le produit {pid} doit ?tre >= 0."
                    )
                normalized_thresholds[int(pid)] = float(thresh)

        if zone_id is not None:
            self._get_zone_or_raise(zone_id)

        products = []
        if hasattr(self.product_repo, "list_all"):
            products = list(self.product_repo.list_all())
        elif hasattr(self.product_repo, "session_maker"):
            from n_logi_pro.infrastructure.repositories_sqlite import ProductORM, _product_to_domain

            with self.product_repo.session_maker() as session:
                rows = session.scalars(select(ProductORM).order_by(ProductORM.id.asc())).all()
                products = [_product_to_domain(r) for r in rows]

        alerts: list[dict[str, object]] = []
        for product in products:
            if product.id is None:
                continue
            threshold = normalized_thresholds.get(product.id, float(default_threshold))
            batches = self.find_batches(
                zone_id=zone_id,
                product_id=product.id,
                exclude_expired=exclude_expired,
                reference_time=reference_time,
            )
            current_stock = float(
                sum(
                    b.available_quantity if use_available_only else b.quantity
                    for b in batches
                )
            )
            if current_stock <= threshold:
                deficit = max(0.0, threshold - current_stock)
                alerts.append(
                    {
                        "product_id": product.id,
                        "sku": product.sku,
                        "name": product.name,
                        "unit": product.unit,
                        "zone_id": zone_id,
                        "current_stock": current_stock,
                        "threshold": threshold,
                        "deficit": float(deficit),
                        "suggested_reorder_qty": float(deficit),
                    }
                )

        return alerts

    def reconcile_batch_count(
        self,
        batch_id: int,
        counted_quantity: float,
        reason: str = "Inventaire physique",
    ) -> dict[str, object]:
        if counted_quantity < 0:
            raise ValueError("La quantit? compt?e lors de l'inventaire ne peut pas ?tre n?gative.")

        batch = self._get_batch_or_raise(batch_id)
        previous_quantity = float(batch.quantity)
        delta = float(counted_quantity) - previous_quantity

        if abs(delta) <= 1e-9:
            return {
                "batch_id": batch.id,
                "batch_code": batch.batch_code,
                "previous_quantity": previous_quantity,
                "counted_quantity": float(counted_quantity),
                "delta": 0.0,
                "adjusted": False,
                "batch": batch,
                "movement": None,
            }

        cleaned_reason = (reason or "").strip() or "Inventaire physique"
        adj_reason = (
            f"{cleaned_reason} (comptage: {counted_quantity:g} vs th?orique: {previous_quantity:g})"
        )
        from n_logi_pro.domain.schemas import AdjustmentMovementCommand

        cmd = AdjustmentMovementCommand(
            batch_id=batch_id,
            delta_quantity=delta,
            reason=adj_reason,
        )
        updated_batch, movement = self.execute_adjustment(cmd)
        return {
            "batch_id": updated_batch.id,
            "batch_code": updated_batch.batch_code,
            "previous_quantity": previous_quantity,
            "counted_quantity": float(updated_batch.quantity),
            "delta": float(delta),
            "adjusted": True,
            "batch": updated_batch,
            "movement": movement,
        }

    def _collect_warehouse_batches_and_movements(
        self,
        warehouse_id: int,
    ) -> tuple[list[StockBatch], list[StockMovement]]:
        summary = self.get_warehouse_inventory_summary(warehouse_id=warehouse_id)
        zone_ids = {
            int(z["zone_id"])
            for z in summary["zones"]
            if z["zone_id"] is not None
        }

        batches: list[StockBatch] = []
        if hasattr(self.batch_repo, "list_all"):
            batches = [b for b in self.batch_repo.list_all() if b.zone_id in zone_ids]
        else:
            for zid in sorted(zone_ids):
                if hasattr(self.batch_repo, "list_by_zone"):
                    batches.extend(self.batch_repo.list_by_zone(zid))
        batches.sort(key=lambda b: b.id or 0)

        batch_ids = {int(b.id) for b in batches if b.id is not None}
        movements: list[StockMovement] = []
        if hasattr(self.movement_repo, "list_all"):
            movements = [m for m in self.movement_repo.list_all() if m.batch_id in batch_ids]
        else:
            for bid in sorted(batch_ids):
                movements.extend(self.get_batch_movement_history(bid))
        movements.sort(
            key=lambda m: (
                m.created_at.timestamp() if m.created_at is not None else 0.0,
                m.id or 0,
            )
        )
        return batches, movements

    def export_warehouse_full_snapshot_json(
        self,
        warehouse_id: int,
        within_days: int = 7,
        reference_time: datetime | None = None,
    ) -> str:
        summary = self.get_warehouse_inventory_summary(
            warehouse_id=warehouse_id,
            within_days=within_days,
            reference_time=reference_time,
        )
        batches, movements = self._collect_warehouse_batches_and_movements(warehouse_id)

        payload = {
            "summary": summary,
            "batches": [
                {
                    "id": b.id,
                    "product_id": b.product_id,
                    "zone_id": b.zone_id,
                    "batch_code": b.batch_code,
                    "quantity": float(b.quantity),
                    "reserved_quantity": float(b.reserved_quantity),
                    "available_quantity": float(b.available_quantity),
                    "expires_at": b.expires_at,
                }
                for b in batches
            ],
            "movements": [
                {
                    "id": m.id,
                    "batch_id": m.batch_id,
                    "movement_type": m.movement_type.value,
                    "quantity": float(m.quantity),
                    "source_zone_id": m.source_zone_id,
                    "target_zone_id": m.target_zone_id,
                    "reason": m.reason,
                    "created_at": m.created_at,
                }
                for m in movements
            ],
        }

        def _json_default(obj: object) -> object:
            if isinstance(obj, datetime):
                dt = obj.replace(tzinfo=timezone.utc) if obj.tzinfo is None else obj.astimezone(timezone.utc)
                return dt.isoformat()
            raise TypeError(f"Type non s?rialisable en JSON : {type(obj).__name__}")

        return json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default)

    def export_warehouse_movements_csv(
        self,
        warehouse_id: int,
        movement_type: MovementType | None = None,
    ) -> str:
        batches, movements = self._collect_warehouse_batches_and_movements(warehouse_id)
        code_by_batch_id = {int(b.id): b.batch_code for b in batches if b.id is not None}

        if movement_type is not None:
            movements = [m for m in movements if m.movement_type == movement_type]

        buf = io.StringIO()
        fieldnames = [
            "id",
            "batch_id",
            "batch_code",
            "movement_type",
            "quantity",
            "source_zone_id",
            "target_zone_id",
            "reason",
            "created_at",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for m in movements:
            created_str = m.created_at.isoformat() if m.created_at is not None else ""
            writer.writerow(
                {
                    "id": m.id if m.id is not None else "",
                    "batch_id": m.batch_id,
                    "batch_code": code_by_batch_id.get(int(m.batch_id), ""),
                    "movement_type": m.movement_type.value,
                    "quantity": m.quantity,
                    "source_zone_id": m.source_zone_id if m.source_zone_id is not None else "",
                    "target_zone_id": m.target_zone_id if m.target_zone_id is not None else "",
                    "reason": m.reason or "",
                    "created_at": created_str,
                }
            )
        return buf.getvalue()

    def get_zone_load_kg(self, zone_id: int) -> float:
        self._get_zone_or_raise(zone_id)
        if hasattr(self.batch_repo, "get_zone_load_kg"):
            return float(self.batch_repo.get_zone_load_kg(zone_id))
        if hasattr(self.batch_repo, "list_by_zone"):
            return float(sum(b.quantity for b in self.batch_repo.list_by_zone(zone_id)))
        return 0.0

    @staticmethod
    def _ensure_zone_capacity(zone: StorageZone, current_zone_load_kg: float, added_kg: float) -> None:
        if zone.max_capacity_kg is not None and (current_zone_load_kg + added_kg) > zone.max_capacity_kg:
            raise CapacityExceededError(
                f"Capacit? d?pass?e pour la zone '{zone.code}' "
                f"({current_zone_load_kg + added_kg:.2f} kg > {zone.max_capacity_kg:.2f} kg)."
            )

    def execute_inbound(
        self, command: InboundMovementCommand | dict[str, Any]
    ) -> tuple[StockBatch, StockMovement]:
        cmd = (
            command
            if isinstance(command, InboundMovementCommand)
            else InboundMovementCommand.model_validate(command)
        )
        return self.record_inbound(
            batch_id=cmd.batch_id,
            quantity=cmd.quantity,
            target_zone_id=cmd.target_zone_id,
            current_zone_load_kg=cmd.current_zone_load_kg,
            reason=cmd.reason or "Entr?e en stock",
        )

    def execute_outbound(
        self, command: OutboundMovementCommand | dict[str, Any]
    ) -> tuple[StockBatch, StockMovement]:
        cmd = (
            command
            if isinstance(command, OutboundMovementCommand)
            else OutboundMovementCommand.model_validate(command)
        )
        return self.record_outbound(
            batch_id=cmd.batch_id,
            quantity=cmd.quantity,
            reason=cmd.reason or "Sortie de stock",
        )

    def execute_transfer(
        self, command: TransferMovementCommand | dict[str, Any]
    ) -> tuple[StockBatch, StockMovement]:
        cmd = (
            command
            if isinstance(command, TransferMovementCommand)
            else TransferMovementCommand.model_validate(command)
        )
        return self.transfer_batch(
            batch_id=cmd.batch_id,
            target_zone_id=cmd.target_zone_id,
            quantity=cmd.quantity,
            current_target_load_kg=cmd.current_target_load_kg,
            reason=cmd.reason or "Transfert de zone",
        )

    def execute_adjustment(
        self, command: AdjustmentMovementCommand | dict[str, Any]
    ) -> tuple[StockBatch, StockMovement]:
        cmd = (
            command
            if isinstance(command, AdjustmentMovementCommand)
            else AdjustmentMovementCommand.model_validate(command)
        )
        return self.adjust_batch(
            batch_id=cmd.batch_id,
            delta_quantity=cmd.delta_quantity,
            reason=cmd.reason,
        )

    def record_inbound(
        self,
        batch_id: int,
        quantity: float,
        target_zone_id: int | None = None,
        current_zone_load_kg: float | None = None,
        reason: str = "Entr?e en stock",
    ) -> tuple[StockBatch, StockMovement]:
        if quantity <= 0:
            raise ValueError("La quantit? d'entr?e doit ?tre strictement positive.")

        batch = self._get_batch_or_raise(batch_id)
        self._ensure_batch_not_expired(batch)
        product = self._get_product_or_raise(batch.product_id)
        dest_zone_id = target_zone_id if target_zone_id is not None else batch.zone_id
        zone = self._get_zone_or_raise(dest_zone_id)

        self._ensure_zone_compatible(product, zone)
        effective_load = (
            self.get_zone_load_kg(dest_zone_id)
            if current_zone_load_kg is None
            else current_zone_load_kg
        )
        self._ensure_zone_capacity(zone, effective_load, quantity)

        batch.zone_id = zone.id if zone.id is not None else dest_zone_id
        batch.quantity += quantity
        saved_batch = self.batch_repo.save(batch)

        movement = self.movement_repo.save(
            StockMovement(
                id=None,
                batch_id=batch.id if batch.id is not None else batch_id,
                movement_type=MovementType.INBOUND,
                quantity=quantity,
                source_zone_id=None,
                target_zone_id=zone.id,
                reason=reason,
            )
        )
        return saved_batch, movement

    def record_outbound(
        self,
        batch_id: int,
        quantity: float,
        reason: str = "Sortie de stock",
    ) -> tuple[StockBatch, StockMovement]:
        if quantity <= 0:
            raise ValueError("La quantit? de sortie doit ?tre strictement positive.")

        batch = self._get_batch_or_raise(batch_id)
        self._ensure_batch_not_expired(batch)
        if quantity > batch.quantity:
            raise InsufficientStockError(
                f"Stock insuffisant sur le lot '{batch.batch_code}' ({batch.quantity} disponible, {quantity} demand?)."
            )

        source_zone_id = batch.zone_id
        batch.quantity -= quantity
        saved_batch = self.batch_repo.save(batch)

        movement = self.movement_repo.save(
            StockMovement(
                id=None,
                batch_id=batch.id if batch.id is not None else batch_id,
                movement_type=MovementType.OUTBOUND,
                quantity=quantity,
                source_zone_id=source_zone_id,
                target_zone_id=None,
                reason=reason,
            )
        )
        return saved_batch, movement

    def transfer_batch(
        self,
        batch_id: int,
        target_zone_id: int,
        quantity: float | None = None,
        current_target_load_kg: float | None = None,
        reason: str = "Transfert de zone",
    ) -> tuple[StockBatch, StockMovement]:
        batch = self._get_batch_or_raise(batch_id)
        self._ensure_batch_not_expired(batch)
        product = self._get_product_or_raise(batch.product_id)
        source_zone = self._get_zone_or_raise(batch.zone_id)
        target_zone = self._get_zone_or_raise(target_zone_id)

        transfer_qty = batch.quantity if quantity is None else quantity
        if transfer_qty <= 0:
            raise ValueError("La quantit? ? transf?rer doit ?tre strictement positive.")
        if transfer_qty > batch.quantity:
            raise InsufficientStockError(
                f"Stock insuffisant sur le lot '{batch.batch_code}' ({batch.quantity} disponible, {transfer_qty} demand?)."
            )

        self._ensure_zone_compatible(product, target_zone)
        if current_target_load_kg is None:
            raw_load = self.get_zone_load_kg(target_zone_id)
            if batch.zone_id == target_zone_id:
                raw_load = max(0.0, raw_load - batch.quantity)
            effective_target_load = raw_load
        else:
            effective_target_load = current_target_load_kg
        self._ensure_zone_capacity(target_zone, effective_target_load, transfer_qty)

        dest_id = target_zone.id if target_zone.id is not None else target_zone_id
        if abs(transfer_qty - batch.quantity) < 1e-9:
            batch.zone_id = dest_id
            saved_batch = self.batch_repo.save(batch)
            target_batch_id = saved_batch.id if saved_batch.id is not None else batch_id
        else:
            batch.quantity -= transfer_qty
            self.batch_repo.save(batch)

            dest_batch: StockBatch | None = None
            if hasattr(self.batch_repo, "list_by_zone"):
                for candidate in self.batch_repo.list_by_zone(dest_id):
                    if (
                        candidate.product_id == batch.product_id
                        and candidate.batch_code == batch.batch_code
                    ):
                        dest_batch = candidate
                        break

            if dest_batch is not None:
                dest_batch.quantity += transfer_qty
                saved_batch = self.batch_repo.save(dest_batch)
            else:
                saved_batch = self.batch_repo.save(
                    StockBatch(
                        id=None,
                        product_id=batch.product_id,
                        zone_id=dest_id,
                        batch_code=batch.batch_code,
                        quantity=transfer_qty,
                        expires_at=batch.expires_at,
                    )
                )
            target_batch_id = saved_batch.id if saved_batch.id is not None else batch_id

        movement = self.movement_repo.save(
            StockMovement(
                id=None,
                batch_id=target_batch_id,
                movement_type=MovementType.TRANSFER,
                quantity=transfer_qty,
                source_zone_id=source_zone.id,
                target_zone_id=dest_id,
                reason=reason,
            )
        )
        return saved_batch, movement

    def adjust_batch(
        self,
        batch_id: int,
        delta_quantity: float,
        reason: str = "Ajustement d'inventaire",
    ) -> tuple[StockBatch, StockMovement]:
        if delta_quantity == 0:
            raise ValueError("L'ajustement de quantit? ne peut pas ?tre nul.")

        batch = self._get_batch_or_raise(batch_id)
        self._ensure_batch_not_expired(batch)
        new_quantity = batch.quantity + delta_quantity
        if new_quantity < 0:
            raise InsufficientStockError(
                f"L'ajustement ferait passer le lot '{batch.batch_code}' sous z?ro ({new_quantity})."
            )

        batch.quantity = new_quantity
        saved_batch = self.batch_repo.save(batch)

        movement = self.movement_repo.save(
            StockMovement(
                id=None,
                batch_id=batch.id if batch.id is not None else batch_id,
                movement_type=MovementType.ADJUSTMENT,
                quantity=delta_quantity,
                source_zone_id=batch.zone_id if delta_quantity < 0 else None,
                target_zone_id=batch.zone_id if delta_quantity > 0 else None,
                reason=reason,
            )
        )
        return saved_batch, movement


    def safe_delete_batch(self, batch_id: int) -> bool:
        bid = int(batch_id)
        batch = self._get_batch_or_raise(bid)
        qty = float(batch.quantity or 0.0)
        reserved = float(batch.reserved_quantity or 0.0)

        if qty > 1e-9:
            raise ValueError(
                f"Impossible de supprimer le lot #{bid} ({batch.batch_code}) : stock actif restant ({qty:g})."
            )
        if reserved > 1e-9:
            raise ValueError(
                f"Impossible de supprimer le lot #{bid} ({batch.batch_code}) : r?servation active ({reserved:g})."
            )

        target_id = batch.id if batch.id is not None else bid
        if hasattr(self.batch_repo, "delete"):
            self.batch_repo.delete(target_id)
        elif hasattr(self.batch_repo, "remove"):
            self.batch_repo.remove(target_id)
        else:
            raise AttributeError("batch_repo ne dispose pas de m?thode delete ou remove.")
        return True

    def safe_delete_zone(self, zone_id: int) -> bool:
        zid = int(zone_id)
        zone = self._get_zone_or_raise(zid)

        batches = self.find_batches(zone_id=zid, exclude_expired=False)
        active_batches = [b for b in batches if float(b.quantity or 0.0) > 1e-9]
        reserved_batches = [b for b in batches if float(b.reserved_quantity or 0.0) > 1e-9]

        if active_batches:
            codes = ", ".join(b.batch_code for b in active_batches)
            raise ValueError(
                f"Impossible de supprimer la zone #{zid} ({zone.code}) : des lots actifs y sont pr?sents ({codes})."
            )
        if reserved_batches:
            codes = ", ".join(b.batch_code for b in reserved_batches)
            raise ValueError(
                f"Impossible de supprimer la zone #{zid} ({zone.code}) : des r?servations actives existent ({codes})."
            )
        if batches:
            raise ValueError(
                f"Impossible de supprimer la zone #{zid} ({zone.code}) : {len(batches)} lot(s) y sont encore rattach?s."
            )

        target_zid = zone.id if zone.id is not None else zid
        if hasattr(self.zone_repo, "delete"):
            self.zone_repo.delete(target_zid)
        elif hasattr(self.zone_repo, "remove"):
            self.zone_repo.remove(target_zid)
        else:
            raise AttributeError("zone_repo ne dispose pas de m?thode delete ou remove.")
        return True



    def safe_delete_product(self, product_id: int) -> bool:
        pid = int(product_id)
        product = self._get_product_or_raise(pid)

        if hasattr(self, "list_batches_by_product"):
            batches = list(self.list_batches_by_product(pid))
        else:
            batches = list(self.find_batches(product_id=pid, exclude_expired=False))

        active_batches = [b for b in batches if float(b.quantity or 0.0) > 1e-9]
        reserved_batches = [b for b in batches if float(b.reserved_quantity or 0.0) > 1e-9]

        if active_batches:
            codes = ", ".join(b.batch_code for b in active_batches)
            raise ValueError(
                f"Impossible de supprimer le produit #{pid} ({product.sku}) : des lots actifs y sont rattach?s ({codes})."
            )
        if reserved_batches:
            codes = ", ".join(b.batch_code for b in reserved_batches)
            raise ValueError(
                f"Impossible de supprimer le produit #{pid} ({product.sku}) : des r?servations actives existent ({codes})."
            )
        if batches:
            raise ValueError(
                f"Impossible de supprimer le produit #{pid} ({product.sku}) : {len(batches)} lot(s) y sont encore rattach?s."
            )

        target_pid = product.id if product.id is not None else pid
        if hasattr(self.product_repo, "delete"):
            self.product_repo.delete(target_pid)
        elif hasattr(self.product_repo, "remove"):
            self.product_repo.remove(target_pid)
        else:
            raise AttributeError("product_repo ne dispose pas de m?thode delete ou remove.")
        return True



    def safe_delete_warehouse(self, warehouse_id: int) -> bool:
        wid = int(warehouse_id)
        if hasattr(self, "_get_warehouse_or_raise"):
            warehouse = self._get_warehouse_or_raise(wid)
        else:
            warehouse = self.warehouse_repo.get_by_id(wid)
            if warehouse is None:
                raise ValueError(f"Entrep?t introuvable : #{wid}.")

        if hasattr(self, "list_zones_by_warehouse"):
            zones = list(self.list_zones_by_warehouse(wid))
        elif hasattr(self.zone_repo, "list_by_warehouse"):
            zones = list(self.zone_repo.list_by_warehouse(wid))
        elif hasattr(self.zone_repo, "list_all"):
            zones = [z for z in self.zone_repo.list_all() if int(z.warehouse_id) == wid]
        else:
            raise AttributeError("Impossible de lister les zones rattach?es ? l'entrep?t.")

        zone_ids = [int(z.id) for z in zones if z.id is not None]
        attached_batches = []
        for zid in zone_ids:
            attached_batches.extend(self.find_batches(zone_id=zid, exclude_expired=False))

        active_batches = [b for b in attached_batches if float(b.quantity or 0.0) > 1e-9]
        reserved_batches = [b for b in attached_batches if float(b.reserved_quantity or 0.0) > 1e-9]

        wh_label = getattr(warehouse, "name", f"#{wid}")
        if active_batches:
            codes = ", ".join(b.batch_code for b in active_batches)
            raise ValueError(
                f"Impossible de supprimer l'entrep?t #{wid} ({wh_label}) : des lots actifs y sont rattach?s ({codes})."
            )
        if reserved_batches:
            codes = ", ".join(b.batch_code for b in reserved_batches)
            raise ValueError(
                f"Impossible de supprimer l'entrep?t #{wid} ({wh_label}) : des r?servations actives existent ({codes})."
            )
        if attached_batches:
            raise ValueError(
                f"Impossible de supprimer l'entrep?t #{wid} ({wh_label}) : {len(attached_batches)} lot(s) y sont encore rattach?s."
            )
        if zones:
            codes = ", ".join(z.code for z in zones)
            raise ValueError(
                f"Impossible de supprimer l'entrep?t #{wid} ({wh_label}) : {len(zones)} zone(s) y sont encore rattach?es ({codes})."
            )

        target_wid = warehouse.id if getattr(warehouse, "id", None) is not None else wid
        if hasattr(self.warehouse_repo, "delete"):
            self.warehouse_repo.delete(target_wid)
        elif hasattr(self.warehouse_repo, "remove"):
            self.warehouse_repo.remove(target_wid)
        else:
            raise AttributeError("warehouse_repo ne dispose pas de m?thode delete ou remove.")
        return True



    def release_all_reservations_for_batch(self, batch_id: int) -> float:
        bid = int(batch_id)
        batch = self._get_batch_or_raise(bid)
        current_reserved = float(batch.reserved_quantity or 0.0)
        if current_reserved <= 1e-9:
            batch.reserved_quantity = 0.0
            return 0.0

        if hasattr(self, "release_stock"):
            sig = inspect.signature(self.release_stock)
            params = list(sig.parameters.keys())
            try:
                if len(params) >= 3:
                    self.release_stock(bid, current_reserved)
                else:
                    self.release_stock(bid, quantity=current_reserved)
                refreshed = self._get_batch_or_raise(bid)
                if float(refreshed.reserved_quantity or 0.0) > 1e-9:
                    refreshed.reserved_quantity = 0.0
                    self.batch_repo.save(refreshed)
                return current_reserved
            except Exception:
                pass

        batch.reserved_quantity = 0.0
        self.batch_repo.save(batch)
        return current_reserved

