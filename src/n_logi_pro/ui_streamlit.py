from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from n_logi_pro.domain.models import Product, StockBatch, StorageZone, Warehouse
from n_logi_pro.domain.services import StockService
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductORM,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StockMovementRepositoryImpl,
    StorageZoneORM,
    StorageZoneRepositoryImpl,
    WarehouseORM,
    WarehouseRepositoryImpl,
    _product_to_domain,
    _warehouse_to_domain,
)

try:
    import streamlit as st
except ImportError:  # pragma: no cover
    st = None  # type: ignore[assignment]


def build_stock_service(db_path: str | Path) -> tuple[StockService, WarehouseRepositoryImpl]:
    db_file = str(db_path)
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    service = StockService(
        warehouse_repo=wh_repo,
        zone_repo=StorageZoneRepositoryImpl(db_file),
        product_repo=ProductRepositoryImpl(db_file),
        batch_repo=StockBatchRepositoryImpl(db_file),
        movement_repo=StockMovementRepositoryImpl(db_file),
    )
    return service, wh_repo


def list_warehouses(wh_repo: WarehouseRepositoryImpl) -> list[Warehouse]:
    with wh_repo.session_maker() as session:
        rows = session.scalars(select(WarehouseORM).order_by(WarehouseORM.id.asc())).all()
        return [_warehouse_to_domain(r) for r in rows]


def list_zones_for_warehouse(service: StockService, warehouse_id: int) -> list[StorageZone]:
    if hasattr(service.zone_repo, "list_by_warehouse"):
        return list(service.zone_repo.list_by_warehouse(warehouse_id))
    if hasattr(service.zone_repo, "session_maker"):
        with service.zone_repo.session_maker() as session:
            rows = session.scalars(
                select(StorageZoneORM)
                .where(StorageZoneORM.warehouse_id == warehouse_id)
                .order_by(StorageZoneORM.id.asc())
            ).all()
            return [
                StorageZone(
                    id=r.id,
                    warehouse_id=r.warehouse_id,
                    code=r.code,
                    compatible_product_types=list(r.compatible_product_types or []),
                    max_capacity_kg=r.max_capacity_kg,
                )
                for r in rows
            ]
    return []


def list_products(service: StockService) -> list[Product]:
    if hasattr(service.product_repo, "list_all"):
        return list(service.product_repo.list_all())
    if hasattr(service.product_repo, "session_maker"):
        with service.product_repo.session_maker() as session:
            rows = session.scalars(select(ProductORM).order_by(ProductORM.id.asc())).all()
            return [_product_to_domain(r) for r in rows]
    return []


def list_batches_for_warehouse(
    service: StockService,
    warehouse_id: int,
    exclude_expired: bool = False,
) -> list[StockBatch]:
    zones = list_zones_for_warehouse(service, warehouse_id)
    batches: list[StockBatch] = []
    for z in zones:
        if z.id is None:
            continue
        batches.extend(service.find_batches(zone_id=int(z.id), exclude_expired=exclude_expired))
    batches.sort(key=lambda b: b.id or 0)
    return batches


def batches_to_rows(batches: list[StockBatch], product_map: dict[int, Product]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for b in batches:
        prod = product_map.get(b.product_id)
        rows.append(
            {
                "batch_id": b.id,
                "batch_code": b.batch_code,
                "sku": prod.sku if prod else str(b.product_id),
                "product_name": prod.name if prod else f"Produit #{b.product_id}",
                "zone_id": b.zone_id,
                "quantity": float(b.quantity),
                "reserved_quantity": float(b.reserved_quantity),
                "available_quantity": float(b.available_quantity),
                "expires_at": b.expires_at.isoformat() if b.expires_at else None,
            }
        )
    return rows


def submit_inbound_form(
    service: StockService,
    zone_id: int,
    product_id: int,
    batch_code: str,
    quantity: float,
    reason: str = "R?ception stock",
    expires_at: datetime | None = None,
) -> dict[str, Any]:
    cleaned_code = (batch_code or "").strip()
    if not cleaned_code:
        return {"ok": False, "message": "Le code de lot est obligatoire pour une entr?e.", "data": None}
    try:
        service._get_zone_or_raise(int(zone_id))
        service._get_product_or_raise(int(product_id))

        exp_utc = None
        if expires_at is not None:
            exp_utc = (
                expires_at.replace(tzinfo=timezone.utc)
                if expires_at.tzinfo is None
                else expires_at.astimezone(timezone.utc)
            )

        existing = [
            b
            for b in service.find_batches(
                zone_id=int(zone_id),
                product_id=int(product_id),
                exclude_expired=False,
            )
            if b.batch_code == cleaned_code and b.id is not None
        ]
        if existing:
            target_batch = existing[0]
        else:
            target_batch = service.batch_repo.save(
                StockBatch(
                    id=None,
                    product_id=int(product_id),
                    zone_id=int(zone_id),
                    batch_code=cleaned_code,
                    quantity=0.0,
                    reserved_quantity=0.0,
                    expires_at=exp_utc,
                )
            )

        cleaned_reason = (reason or "").strip() or "R?ception stock"
        if hasattr(service, "execute_inbound"):
            from n_logi_pro.domain.schemas import InboundMovementCommand

            cmd = InboundMovementCommand(
                batch_id=int(target_batch.id),
                quantity=float(quantity),
                target_zone_id=int(zone_id),
                reason=cleaned_reason,
            )
            batch, movement = service.execute_inbound(cmd)
        else:
            batch, movement = service.record_inbound(
                batch_id=int(target_batch.id),
                quantity=float(quantity),
                target_zone_id=int(zone_id),
                reason=cleaned_reason,
            )
        return {
            "ok": True,
            "message": f"Entr?e enregistr?e : +{float(quantity):g} sur lot {batch.batch_code}.",
            "data": {"batch": batch, "movement": movement},
        }
    except Exception as exc:
        return {"ok": False, "message": str(exc), "data": None}



def submit_outbound_form(
    service: StockService,
    batch_id: int,
    quantity: float,
    reason: str = "Sortie stock",
) -> dict[str, Any]:
    try:
        batch, movement = service.record_outbound(
            batch_id=int(batch_id),
            quantity=float(quantity),
            reason=(reason or "").strip() or "Sortie stock",
        )
        return {
            "ok": True,
            "message": f"Sortie enregistr?e : -{float(quantity):g} sur lot {batch.batch_code} (reste : {batch.quantity:g}).",
            "data": {"batch": batch, "movement": movement},
        }
    except Exception as exc:
        return {"ok": False, "message": str(exc), "data": None}


def submit_transfer_form(
    service: StockService,
    batch_id: int,
    target_zone_id: int,
    quantity: float | None = None,
    reason: str = "Transfert inter-zone",
) -> dict[str, Any]:
    try:
        cleaned_reason = (reason or "").strip() or "Transfert inter-zone"
        if hasattr(service, "transfer_batch"):
            res = service.transfer_batch(
                batch_id=int(batch_id),
                target_zone_id=int(target_zone_id),
                quantity=float(quantity) if quantity is not None else None,
                reason=cleaned_reason,
            )
        elif hasattr(service, "execute_transfer"):
            from n_logi_pro.domain.schemas import TransferMovementCommand

            cmd = TransferMovementCommand(
                batch_id=int(batch_id),
                target_zone_id=int(target_zone_id),
                quantity=float(quantity) if quantity is not None else None,
                reason=cleaned_reason,
            )
            res = service.execute_transfer(cmd)
        else:
            return {
                "ok": False,
                "message": "Aucune m?thode de transfert disponible sur StockService.",
                "data": None,
            }
        return {
            "ok": True,
            "message": f"Transfert effectu? vers la zone #{target_zone_id}.",
            "data": res,
        }
    except Exception as exc:
        return {"ok": False, "message": str(exc), "data": None}


def submit_inventory_form(
    service: StockService,
    batch_id: int,
    counted_quantity: float,
    reason: str = "Inventaire physique",
) -> dict[str, Any]:
    try:
        res = service.reconcile_batch_count(
            batch_id=int(batch_id),
            counted_quantity=float(counted_quantity),
            reason=(reason or "").strip() or "Inventaire physique",
        )
        delta = float(res["delta"])
        if res["adjusted"]:
            msg = (
                f"Inventaire r?gularis? sur lot {res['batch_code']} : "
                f"?cart {delta:+g} (nouvelle quantit? : {res['counted_quantity']:g})."
            )
        else:
            msg = f"Inventaire conforme sur lot {res['batch_code']} (aucun ?cart, {res['counted_quantity']:g})."
        return {"ok": True, "message": msg, "data": res}
    except Exception as exc:
        return {"ok": False, "message": str(exc), "data": None}


def plan_fefo_fifo_allocation(
    service: StockService,
    product_id: int,
    quantity: float,
    strategy: str = "fefo",
    zone_id: int | None = None,
    use_available_only: bool = True,
) -> dict[str, Any]:
    try:
        plan = service.plan_outbound_allocation(
            product_id=int(product_id),
            quantity=float(quantity),
            strategy=strategy.strip().lower(),
            zone_id=int(zone_id) if zone_id is not None else None,
            use_available_only=bool(use_available_only),
        )
        formatted_plan: list[dict[str, Any]] = []
        for step in plan:
            exp = step.get("expires_at")
            exp_str = exp.isoformat() if isinstance(exp, datetime) else (str(exp) if exp is not None else None)
            formatted_plan.append(
                {
                    "batch_id": step.get("batch_id"),
                    "batch_code": step.get("batch_code"),
                    "zone_id": step.get("zone_id"),
                    "allocated_quantity": float(step.get("allocated_quantity", 0.0)),
                    "expires_at": exp_str,
                    "strategy": step.get("strategy"),
                }
            )
        return {
            "ok": True,
            "message": f"Plan {strategy.strip().upper()} calcul? : {len(formatted_plan)} lot(s) retenu(s).",
            "data": formatted_plan,
        }
    except Exception as exc:
        return {"ok": False, "message": str(exc), "data": []}


def consume_fefo_fifo_allocation(
    service: StockService,
    product_id: int,
    quantity: float,
    strategy: str = "fefo",
    zone_id: int | None = None,
    reason: str = "Sortie FEFO/FIFO",
    use_available_only: bool = True,
) -> dict[str, Any]:
    try:
        cleaned_reason = (reason or "").strip() or f"Sortie {strategy.strip().upper()}"
        consumed = service.consume_outbound_allocation(
            product_id=int(product_id),
            quantity=float(quantity),
            strategy=strategy.strip().lower(),
            zone_id=int(zone_id) if zone_id is not None else None,
            reason=cleaned_reason,
            use_available_only=bool(use_available_only),
        )
        rows: list[dict[str, Any]] = []
        for updated_batch, movement in consumed:
            rows.append(
                {
                    "batch_id": updated_batch.id,
                    "batch_code": updated_batch.batch_code,
                    "zone_id": updated_batch.zone_id,
                    "remaining_quantity": float(updated_batch.quantity),
                    "moved_quantity": float(movement.quantity),
                    "movement_id": movement.id,
                }
            )
        return {
            "ok": True,
            "message": f"Consommation {strategy.strip().upper()} ex?cut?e sur {len(rows)} lot(s).",
            "data": rows,
        }
    except Exception as exc:
        return {"ok": False, "message": str(exc), "data": []}


def fetch_batch_movement_history_rows(
    service: StockService,
    batch_id: int,
    movement_type: str | None = None,
) -> dict[str, Any]:
    try:
        bid = int(batch_id)
        service._get_batch_or_raise(bid)

        raw_movements: list[Any] = []
        if hasattr(service, "get_batch_movement_history"):
            raw_movements = list(service.get_batch_movement_history(bid))
        elif hasattr(service, "list_batch_movements"):
            raw_movements = list(service.list_batch_movements(bid))
        elif hasattr(service, "movement_repo") and hasattr(service.movement_repo, "list_by_batch"):
            raw_movements = list(service.movement_repo.list_by_batch(bid))

        wanted_type = (movement_type or "").strip().lower()
        if wanted_type in ("", "all", "tous"):
            wanted_type = ""

        rows: list[dict[str, Any]] = []
        for mv in raw_movements:
            mv_type_raw = getattr(mv, "movement_type", None)
            if mv_type_raw is None and isinstance(mv, dict):
                mv_type_raw = mv.get("movement_type")
            mv_type_val = (
                mv_type_raw.value if hasattr(mv_type_raw, "value") else str(mv_type_raw or "")
            )
            if wanted_type and mv_type_val.strip().lower() != wanted_type:
                continue

            created_raw = getattr(mv, "created_at", None)
            if created_raw is None and isinstance(mv, dict):
                created_raw = mv.get("created_at")
            created_str = (
                created_raw.isoformat()
                if isinstance(created_raw, datetime)
                else (str(created_raw) if created_raw is not None else None)
            )

            rows.append(
                {
                    "movement_id": getattr(mv, "id", mv.get("id") if isinstance(mv, dict) else None),
                    "batch_id": getattr(mv, "batch_id", mv.get("batch_id") if isinstance(mv, dict) else bid),
                    "movement_type": mv_type_val,
                    "quantity": float(
                        getattr(mv, "quantity", mv.get("quantity", 0.0) if isinstance(mv, dict) else 0.0)
                    ),
                    "source_zone_id": getattr(
                        mv, "source_zone_id", mv.get("source_zone_id") if isinstance(mv, dict) else None
                    ),
                    "target_zone_id": getattr(
                        mv, "target_zone_id", mv.get("target_zone_id") if isinstance(mv, dict) else None
                    ),
                    "reason": getattr(mv, "reason", mv.get("reason") if isinstance(mv, dict) else None),
                    "created_at": created_str,
                }
            )

        return {
            "ok": True,
            "message": f"{len(rows)} mouvement(s) trouv?(s) pour le lot #{bid}.",
            "data": rows,
        }
    except Exception as exc:
        return {"ok": False, "message": str(exc), "data": []}


def render_app() -> None:
    if st is None:  # pragma: no cover
        raise RuntimeError("Streamlit n'est pas install?. Installez-le avec : pip install streamlit")

    st.set_page_config(page_title="n_logi_pro ? Inventaire & Conformit?", layout="wide")
    st.title("n_logi_pro ? Supervision d'inventaire, alertes et conformit?")

    st.sidebar.header("Connexion base SQLite")
    db_input = st.sidebar.text_input("Chemin de la base (.db)", value="n_logi_pro.db")
    within_days = int(
        st.sidebar.number_input("Horizon expiration (jours)", min_value=0, max_value=365, value=7, step=1)
    )
    exclude_expired = st.sidebar.checkbox("Exclure les lots expir?s dans les recherches", value=True)

    db_file = Path(db_input)
    if not db_file.exists():
        st.warning(
            f"La base `{db_file}` n'existe pas encore. Indique un chemin valide dans la barre lat?rale "
            "ou cr?e la base via l'application / les commandes `n_logi_pro`."
        )
        return

    service, wh_repo = build_stock_service(db_file)
    warehouses = list_warehouses(wh_repo)
    if not warehouses:
        st.info("Aucun entrep?t trouv? dans cette base SQLite.")
        return

    wh_labels = {
        f"{wh.name} (ID {wh.id}) ? {wh.location or 'Sans localisation'}": wh.id
        for wh in warehouses
        if wh.id is not None
    }
    selected_wh_label = st.sidebar.selectbox("Entrep?t actif", options=list(wh_labels.keys()))
    warehouse_id = int(wh_labels[selected_wh_label])

    summary = service.get_warehouse_inventory_summary(warehouse_id=warehouse_id, within_days=within_days)
    zones = list_zones_for_warehouse(service, warehouse_id)
    products = list_products(service)
    product_map = {int(p.id): p for p in products if p.id is not None}
    warehouse_batches = list_batches_for_warehouse(service, warehouse_id, exclude_expired=False)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Charge totale (kg)", f"{float(summary['total_load_kg']):.1f}")
    total_cap = summary["total_capacity_kg"]
    col2.metric("Capacit? totale (kg)", f"{float(total_cap):.1f}" if total_cap is not None else "Illimit?e")
    col3.metric("Zones actives", str(len(summary["zones"])))
    col4.metric("Lots expir?s / ?ch?ance", str(len(summary["expired_or_expiring_batches"])))

    tab_inv, tab_ops, tab_alerts, tab_audit = st.tabs(
        ["Inventaire & Rapport", "Op?rations & Inventaire", "Alertes Stock Bas", "Audit de Conformit?"]
    )

    with tab_inv:
        st.subheader("Synth?se par zone")
        st.dataframe(summary["zones"], use_container_width=True)

        st.subheader("Rapport texte format?")
        report_txt = service.format_warehouse_inventory_report(
            warehouse_id=warehouse_id, within_days=within_days
        )
        st.code(report_txt, language="text")

        st.subheader("Recherche filtr?e de lots")
        zone_options: dict[str, int | None] = {"Toutes les zones": None}
        for z in summary["zones"]:
            if z["zone_id"] is not None:
                zone_options[f"{z['code']} (ID {z['zone_id']})"] = int(z["zone_id"])

        prod_options: dict[str, int | None] = {"Tous les produits": None}
        for p in products:
            if p.id is not None:
                prod_options[f"{p.sku} ? {p.name}"] = int(p.id)

        f_col1, f_col2 = st.columns(2)
        sel_zone_key = f_col1.selectbox("Filtrer par zone", options=list(zone_options.keys()))
        sel_prod_key = f_col2.selectbox("Filtrer par produit", options=list(prod_options.keys()))

        batches = service.find_batches(
            zone_id=zone_options[sel_zone_key],
            product_id=prod_options[sel_prod_key],
            exclude_expired=exclude_expired,
        )
        st.dataframe(batches_to_rows(batches, product_map), use_container_width=True)

        exp_col1, exp_col2 = st.columns(2)
        exp_col1.download_button(
            label="T?l?charger synth?se JSON",
            data=service.export_warehouse_summary_json(warehouse_id=warehouse_id, within_days=within_days),
            file_name=f"warehouse_{warehouse_id}_summary.json",
            mime="application/json",
        )
        exp_col2.download_button(
            label="T?l?charger mouvements CSV",
            data=service.export_warehouse_movements_csv(warehouse_id=warehouse_id),
            file_name=f"warehouse_{warehouse_id}_movements.csv",
            mime="text/csv",
        )

    with tab_ops:
        st.subheader("Mouvements de stock et inventaire physique")
        zone_map_labels = {
            f"{z.code} (Zone #{z.id})": int(z.id)
            for z in zones
            if z.id is not None
        }
        prod_map_labels = {
            f"{p.sku} ? {p.name} ({p.unit})": int(p.id)
            for p in products
            if p.id is not None
        }
        batch_map_labels = {
            f"{b.batch_code} (Lot #{b.id} | Zone #{b.zone_id} | Qt? {b.quantity:g})": int(b.id)
            for b in warehouse_batches
            if b.id is not None
        }

        op_col1, op_col2 = st.columns(2)

        with op_col1:
            st.markdown("#### 1. Entr?e de stock (Inbound)")
            with st.form(f"form_inbound_{warehouse_id}"):
                in_zone_key = st.selectbox("Zone cible", options=list(zone_map_labels.keys()) or ["Aucune zone"])
                in_prod_key = st.selectbox("Produit", options=list(prod_map_labels.keys()) or ["Aucun produit"])
                in_code = st.text_input("Code de lot", placeholder="LOT-2026-001")
                in_qty = st.number_input("Quantit? ? entrer", min_value=0.01, value=10.0, step=1.0)
                in_reason = st.text_input("Motif d'entr?e", value="R?ception fournisseur")
                in_submitted = st.form_submit_button("Enregistrer l'entr?e")
                if in_submitted and zone_map_labels and prod_map_labels:
                    res = submit_inbound_form(
                        service=service,
                        zone_id=zone_map_labels[in_zone_key],
                        product_id=prod_map_labels[in_prod_key],
                        batch_code=in_code,
                        quantity=float(in_qty),
                        reason=in_reason,
                    )
                    (st.success if res["ok"] else st.error)(res["message"])

            st.markdown("#### 2. Sortie de stock (Outbound)")
            with st.form(f"form_outbound_{warehouse_id}"):
                out_batch_key = st.selectbox("Lot source", options=list(batch_map_labels.keys()) or ["Aucun lot"])
                out_qty = st.number_input("Quantit? ? sortir", min_value=0.01, value=5.0, step=1.0)
                out_reason = st.text_input("Motif de sortie", value="Sortie parcelle / commande")
                out_submitted = st.form_submit_button("Enregistrer la sortie")
                if out_submitted and batch_map_labels:
                    res = submit_outbound_form(
                        service=service,
                        batch_id=batch_map_labels[out_batch_key],
                        quantity=float(out_qty),
                        reason=out_reason,
                    )
                    (st.success if res["ok"] else st.error)(res["message"])

        with op_col2:
            st.markdown("#### 3. Transfert de lot (Transfer)")
            with st.form(f"form_transfer_{warehouse_id}"):
                tr_batch_key = st.selectbox(
                    "Lot ? transf?rer",
                    options=list(batch_map_labels.keys()) or ["Aucun lot"],
                    key=f"tr_batch_{warehouse_id}",
                )
                tr_zone_key = st.selectbox(
                    "Zone destination",
                    options=list(zone_map_labels.keys()) or ["Aucune zone"],
                    key=f"tr_zone_{warehouse_id}",
                )
                tr_partial = st.checkbox("Transfert partiel (fractionnement)", value=True)
                tr_qty = st.number_input(
                    "Quantit? transf?r?e (si partiel)",
                    min_value=0.01,
                    value=5.0,
                    step=1.0,
                )
                tr_reason = st.text_input("Motif de transfert", value="R?organisation inter-zone")
                tr_submitted = st.form_submit_button("Ex?cuter le transfert")
                if tr_submitted and batch_map_labels and zone_map_labels:
                    res = submit_transfer_form(
                        service=service,
                        batch_id=batch_map_labels[tr_batch_key],
                        target_zone_id=zone_map_labels[tr_zone_key],
                        quantity=float(tr_qty) if tr_partial else None,
                        reason=tr_reason,
                    )
                    (st.success if res["ok"] else st.error)(res["message"])

            st.markdown("#### 4. Inventaire physique (Reconciliation)")
            with st.form(f"form_inventory_{warehouse_id}"):
                inv_batch_key = st.selectbox(
                    "Lot inventori?",
                    options=list(batch_map_labels.keys()) or ["Aucun lot"],
                    key=f"inv_batch_{warehouse_id}",
                )
                inv_counted = st.number_input(
                    "Quantit? compt?e sur le terrain",
                    min_value=0.0,
                    value=0.0,
                    step=1.0,
                )
                inv_reason = st.text_input("Motif d'inventaire", value="Inventaire physique")
                inv_submitted = st.form_submit_button("Valider le comptage")
                if inv_submitted and batch_map_labels:
                    res = submit_inventory_form(
                        service=service,
                        batch_id=batch_map_labels[inv_batch_key],
                        counted_quantity=float(inv_counted),
                        reason=inv_reason,
                    )
                    (st.success if res["ok"] else st.error)(res["message"])

        st.markdown("---")
        st.subheader("Planification et consommation FEFO / FIFO")
        fefo_zone_options: dict[str, int | None] = {"Toutes les zones": None}
        for z in zones:
            if z.id is not None:
                fefo_zone_options[f"{z.code} (Zone #{z.id})"] = int(z.id)

        with st.form(f"form_fefo_fifo_{warehouse_id}"):
            f_col_a, f_col_b, f_col_c = st.columns(3)
            fefo_prod_key = f_col_a.selectbox(
                "Produit ? allouer",
                options=list(prod_map_labels.keys()) or ["Aucun produit"],
                key=f"fefo_prod_{warehouse_id}",
            )
            fefo_strategy = f_col_b.selectbox(
                "Strat?gie",
                options=["fefo", "fifo"],
                key=f"fefo_strat_{warehouse_id}",
            )
            fefo_zone_key = f_col_c.selectbox(
                "Zone (optionnel)",
                options=list(fefo_zone_options.keys()),
                key=f"fefo_zone_{warehouse_id}",
            )

            f_col_d, f_col_e, f_col_f = st.columns(3)
            fefo_qty = f_col_d.number_input(
                "Quantit? totale ? sortir",
                min_value=0.01,
                value=10.0,
                step=1.0,
                key=f"fefo_qty_{warehouse_id}",
            )
            fefo_avail_only = f_col_e.checkbox(
                "Stock disponible uniquement (hors r?servations)",
                value=True,
                key=f"fefo_avail_{warehouse_id}",
            )
            fefo_reason = f_col_f.text_input(
                "Motif de sortie",
                value="Pr?paration commande FEFO/FIFO",
                key=f"fefo_reason_{warehouse_id}",
            )

            b_col1, b_col2 = st.columns(2)
            sim_clicked = b_col1.form_submit_button("Simuler le plan d'allocation")
            exec_clicked = b_col2.form_submit_button("Consommer selon le plan")

            if (sim_clicked or exec_clicked) and prod_map_labels:
                pid = prod_map_labels[fefo_prod_key]
                zid = fefo_zone_options[fefo_zone_key]
                if sim_clicked:
                    sim_res = plan_fefo_fifo_allocation(
                        service=service,
                        product_id=pid,
                        quantity=float(fefo_qty),
                        strategy=fefo_strategy,
                        zone_id=zid,
                        use_available_only=fefo_avail_only,
                    )
                    (st.success if sim_res["ok"] else st.error)(sim_res["message"])
                    if sim_res["data"]:
                        st.dataframe(sim_res["data"], use_container_width=True)
                elif exec_clicked:
                    cons_res = consume_fefo_fifo_allocation(
                        service=service,
                        product_id=pid,
                        quantity=float(fefo_qty),
                        strategy=fefo_strategy,
                        zone_id=zid,
                        reason=fefo_reason,
                        use_available_only=fefo_avail_only,
                    )
                    (st.success if cons_res["ok"] else st.error)(cons_res["message"])
                    if cons_res["data"]:
                        st.dataframe(cons_res["data"], use_container_width=True)

        st.markdown("---")
        st.subheader("Historique des mouvements par lot")
        if batch_map_labels:
            h_col1, h_col2 = st.columns(2)
            hist_batch_key = h_col1.selectbox(
                "Lot ? inspecter",
                options=list(batch_map_labels.keys()),
                key=f"hist_batch_{warehouse_id}",
            )
            hist_type_choice = h_col2.selectbox(
                "Filtrer par type de mouvement",
                options=["Tous", "inbound", "outbound", "transfer", "adjustment"],
                key=f"hist_type_{warehouse_id}",
            )
            hist_res = fetch_batch_movement_history_rows(
                service=service,
                batch_id=batch_map_labels[hist_batch_key],
                movement_type=None if hist_type_choice == "Tous" else hist_type_choice,
            )
            if hist_res["ok"]:
                st.caption(hist_res["message"])
                st.dataframe(hist_res["data"], use_container_width=True)
            else:
                st.error(hist_res["message"])
        else:
            st.info("Aucun lot disponible dans cet entrep?t.")

        st.markdown("---")
        st.subheader("Suppression s?curis?e (lot, zone, produit)")
        sd_col1, sd_col2, sd_col3 = st.columns(3)

        with sd_col1:
            with st.form(f"form_safe_del_batch_{warehouse_id}"):
                st.caption("Suppression d'un lot (vide et sans r?servation)")
                if batch_map_labels:
                    del_batch_key = st.selectbox(
                        "Lot cible",
                        options=list(batch_map_labels.keys()),
                        key=f"del_batch_{warehouse_id}",
                    )
                    del_batch_btn = st.form_submit_button("Supprimer le lot")
                    if del_batch_btn:
                        res_b = submit_safe_delete_batch(service=service, batch_id=batch_map_labels[del_batch_key])
                        (st.success if res_b["ok"] else st.error)(res_b["message"])
                else:
                    st.info("Aucun lot disponible.")
                    st.form_submit_button("Supprimer le lot", disabled=True)

        with sd_col2:
            with st.form(f"form_safe_del_zone_{warehouse_id}"):
                st.caption("Suppression d'une zone (sans lots ni r?servations)")
                zone_del_map = {f"{z.code} (Zone #{z.id})": int(z.id) for z in zones if z.id is not None}
                if zone_del_map:
                    del_zone_key = st.selectbox(
                        "Zone cible",
                        options=list(zone_del_map.keys()),
                        key=f"del_zone_{warehouse_id}",
                    )
                    del_zone_btn = st.form_submit_button("Supprimer la zone")
                    if del_zone_btn:
                        res_z = submit_safe_delete_zone(service=service, zone_id=zone_del_map[del_zone_key])
                        (st.success if res_z["ok"] else st.error)(res_z["message"])
                else:
                    st.info("Aucune zone disponible.")
                    st.form_submit_button("Supprimer la zone", disabled=True)

        with sd_col3:
            with st.form(f"form_safe_del_product_{warehouse_id}"):
                st.caption("Suppression d'un produit (sans lots rattach?s)")
                if prod_map_labels:
                    del_prod_key = st.selectbox(
                        "Produit cible",
                        options=list(prod_map_labels.keys()),
                        key=f"del_prod_{warehouse_id}",
                    )
                    del_prod_btn = st.form_submit_button("Supprimer le produit")
                    if del_prod_btn:
                        res_p = submit_safe_delete_product(service=service, product_id=prod_map_labels[del_prod_key])
                        (st.success if res_p["ok"] else st.error)(res_p["message"])
                else:
                    st.info("Aucun produit disponible.")
                    st.form_submit_button("Supprimer le produit", disabled=True)

    with tab_alerts:
        st.subheader("Configuration des seuils de stock bas")
        default_thresh = float(
            st.number_input("Seuil par d?faut (stock disponible)", min_value=0.0, value=20.0, step=5.0)
        )
        custom_thresholds: dict[int, float] = {}
        if products:
            st.markdown("Seuils personnalis?s par r?f?rence :")
            for p in products:
                if p.id is None:
                    continue
                val = st.number_input(
                    f"Seuil {p.sku} ({p.name}, {p.unit})",
                    min_value=0.0,
                    value=default_thresh,
                    step=5.0,
                    key=f"thresh_{warehouse_id}_{p.id}",
                )
                custom_thresholds[int(p.id)] = float(val)

        alerts = service.check_low_stock_alerts(
            reorder_thresholds=custom_thresholds,
            default_threshold=default_thresh,
            exclude_expired=exclude_expired,
            use_available_only=True,
        )
        st.write(f"**{len(alerts)} produit(s) sous le seuil de r?approvisionnement :**")
        st.dataframe(alerts, use_container_width=True)

    with tab_audit:
        st.subheader("Audit de conformit? de l'entrep?t")
        sat_threshold = float(
            st.slider("Seuil de saturation des zones", min_value=0.1, max_value=1.0, value=0.9, step=0.05)
        )
        audit_res = service.audit_warehouse_compliance(
            warehouse_id=warehouse_id,
            high_utilization_threshold=sat_threshold,
        )
        if audit_res["is_compliant"]:
            st.success("Entrep?t conforme : aucun lot expir?, aucune zone satur?e ni anomalie d?tect?e.")
        else:
            st.error(
                f"Non-conformit?s d?tect?es ? Lots expir?s : {audit_res['expired_batch_count']} | "
                f"Zones satur?es : {len(audit_res['saturated_zones'])} | "
                f"Sur-r?servations : {len(audit_res['over_reserved_batches'])} | "
                f"Stocks n?gatifs : {len(audit_res['negative_stock_batches'])}"
            )
        st.json(audit_res)


if __name__ == "__main__":  # pragma: no cover
    render_app()


def submit_safe_delete_batch(service: StockService, batch_id: int) -> dict[str, Any]:
    try:
        bid = int(batch_id)
        deleted = bool(service.safe_delete_batch(bid))
        return {
            "ok": deleted,
            "message": f"Lot #{bid} supprim? en toute s?curit?." if deleted else f"Suppression du lot #{bid} refus?e.",
            "data": {"batch_id": bid, "deleted": deleted},
        }
    except Exception as exc:
        return {"ok": False, "message": str(exc), "data": None}


def submit_safe_delete_zone(service: StockService, zone_id: int) -> dict[str, Any]:
    try:
        zid = int(zone_id)
        deleted = bool(service.safe_delete_zone(zid))
        return {
            "ok": deleted,
            "message": f"Zone #{zid} supprim?e en toute s?curit?." if deleted else f"Suppression de la zone #{zid} refus?e.",
            "data": {"zone_id": zid, "deleted": deleted},
        }
    except Exception as exc:
        return {"ok": False, "message": str(exc), "data": None}


def submit_safe_delete_product(service: StockService, product_id: int) -> dict[str, Any]:
    try:
        pid = int(product_id)
        deleted = bool(service.safe_delete_product(pid))
        return {
            "ok": deleted,
            "message": f"Produit #{pid} supprim? en toute s?curit?." if deleted else f"Suppression du produit #{pid} refus?e.",
            "data": {"product_id": pid, "deleted": deleted},
        }
    except Exception as exc:
        return {"ok": False, "message": str(exc), "data": None}


def release_batch_reservations_action(service: object, batch_id: int) -> dict[str, object]:
    """Ex?cute la lib?ration compl?te des r?servations d'un lot pour l'interface Streamlit."""
    bid = int(batch_id)
    released_qty = float(service.release_all_reservations_for_batch(bid))  # type: ignore[attr-defined]
    batch_repo = getattr(service, "batch_repo", None)
    updated_batch = batch_repo.get_by_id(bid) if batch_repo is not None and hasattr(batch_repo, "get_by_id") else None
    remaining_reserved = (
        float(getattr(updated_batch, "reserved_quantity", 0.0) or 0.0)
        if updated_batch is not None
        else 0.0
    )
    return {
        "batch_id": bid,
        "released_quantity": released_qty,
        "remaining_reserved": remaining_reserved,
    }


def render_release_all_reservations_section(service: object, batches: list[object] | None = None) -> None:
    """Affiche le contr?le Streamlit permettant de lib?rer toutes les r?servations d'un lot."""
    import streamlit as st

    st.subheader("Lib?ration compl?te des r?servations d'un lot")
    batch_list = list(batches) if batches is not None else []
    if not batch_list and hasattr(service, "batch_repo") and hasattr(service.batch_repo, "list_all"):
        batch_list = list(service.batch_repo.list_all())

    if not batch_list:
        st.info("Aucun lot disponible pour la lib?ration des r?servations.")
        return

    options: dict[str, int] = {}
    for b in batch_list:
        bid = getattr(b, "id", None)
        if bid is None:
            continue
        code = getattr(b, "batch_code", f"Lot #{bid}")
        res_qty = float(getattr(b, "reserved_quantity", 0.0) or 0.0)
        label = f"#{bid} ? {code} (r?serv? : {res_qty:g})"
        options[label] = int(bid)

    if not options:
        st.info("Aucun lot exploitable.")
        return

    selected_label = st.selectbox("Lot cible", list(options.keys()), key="release_all_res_batch_select")
    if st.button("Lib?rer toutes les r?servations du lot", key="release_all_res_batch_btn"):
        try:
            outcome = release_batch_reservations_action(service, options[selected_label])
            st.success(
                f"R?servations lib?r?es pour le lot #{outcome['batch_id']} : "
                f"{float(outcome['released_quantity']):g}."
            )
        except Exception as exc:
            st.error(f"?chec de la lib?ration des r?servations : {exc}")


def safe_delete_warehouse_action(service: object, warehouse_id: int) -> dict[str, object]:
    """Ex?cute la suppression s?curis?e d'un entrep?t pour l'interface Streamlit."""
    wid = int(warehouse_id)
    service.safe_delete_warehouse(wid)  # type: ignore[attr-defined]
    wh_repo = getattr(service, "warehouse_repo", None)
    still_exists = (
        wh_repo.get_by_id(wid) is not None
        if wh_repo is not None and hasattr(wh_repo, "get_by_id")
        else False
    )
    return {
        "warehouse_id": wid,
        "deleted": not still_exists,
    }


def render_safe_delete_warehouse_section(
    service: object, warehouses: list[object] | None = None
) -> None:
    """Affiche le contr?le Streamlit permettant la suppression s?curis?e d'un entrep?t."""
    import streamlit as st

    st.subheader("Suppression s?curis?e d'un entrep?t")
    wh_list = list(warehouses) if warehouses is not None else []
    if not wh_list and hasattr(service, "warehouse_repo") and hasattr(service.warehouse_repo, "list_all"):
        wh_list = list(service.warehouse_repo.list_all())

    if not wh_list:
        st.info("Aucun entrep?t disponible.")
        return

    options: dict[str, int] = {}
    for wh in wh_list:
        wid = getattr(wh, "id", None)
        if wid is None:
            continue
        name = getattr(wh, "name", f"Entrep?t #{wid}")
        loc = getattr(wh, "location", "")
        suffix = f" ({loc})" if loc else ""
        options[f"#{wid} ? {name}{suffix}"] = int(wid)

    if not options:
        st.info("Aucun entrep?t exploitable.")
        return

    selected_label = st.selectbox(
        "Entrep?t cible",
        list(options.keys()),
        key="safe_delete_warehouse_select",
    )
    if st.button("Supprimer l'entrep?t en s?curit?", key="safe_delete_warehouse_btn"):
        try:
            outcome = safe_delete_warehouse_action(service, options[selected_label])
            st.success(f"Entrep?t #{outcome['warehouse_id']} supprim? avec succ?s.")
        except Exception as exc:
            st.error(f"Suppression refus?e : {exc}")


def safe_delete_product_action(service: object, product_id: int) -> dict[str, object]:
    """Ex?cute la suppression s?curis?e d'un produit pour l'interface Streamlit."""
    pid = int(product_id)
    service.safe_delete_product(pid)  # type: ignore[attr-defined]
    prod_repo = getattr(service, "product_repo", None)
    still_exists = (
        prod_repo.get_by_id(pid) is not None
        if prod_repo is not None and hasattr(prod_repo, "get_by_id")
        else False
    )
    return {
        "product_id": pid,
        "deleted": not still_exists,
    }


def render_safe_delete_product_section(
    service: object, products: list[object] | None = None
) -> None:
    """Affiche le contr?le Streamlit permettant la suppression s?curis?e d'un produit."""
    import streamlit as st

    st.subheader("Suppression s?curis?e d'un produit")
    prod_list = list(products) if products is not None else []
    if not prod_list and hasattr(service, "product_repo") and hasattr(service.product_repo, "list_all"):
        prod_list = list(service.product_repo.list_all())

    if not prod_list:
        st.info("Aucun produit disponible.")
        return

    options: dict[str, int] = {}
    for prod in prod_list:
        pid = getattr(prod, "id", None)
        if pid is None:
            continue
        sku = getattr(prod, "sku", "")
        name = getattr(prod, "name", f"Produit #{pid}")
        label = f"#{pid} ? [{sku}] {name}" if sku else f"#{pid} ? {name}"
        options[label] = int(pid)

    if not options:
        st.info("Aucun produit exploitable.")
        return

    selected_label = st.selectbox(
        "Produit cible",
        list(options.keys()),
        key="safe_delete_product_select",
    )
    if st.button("Supprimer le produit en s?curit?", key="safe_delete_product_btn"):
        try:
            outcome = safe_delete_product_action(service, options[selected_label])
            st.success(f"Produit #{outcome['product_id']} supprim? avec succ?s.")
        except Exception as exc:
            st.error(f"Suppression refus?e : {exc}")


def reconcile_batch_action(
    service: object,
    batch_id: int,
    counted_quantity: float,
    reason: str = "R?conciliation inventaire Streamlit",
) -> dict[str, object]:
    """Ex?cute la r?conciliation physique d'un lot pour l'interface Streamlit."""
    import inspect

    bid = int(batch_id)
    qty = float(counted_quantity)
    method = getattr(service, "reconcile_batch_count")
    sig = inspect.signature(method)
    params = [p for name, p in sig.parameters.items() if name != "self"]

    qty_param_name = "counted_quantity"
    for p in params:
        if p.name != "batch_id" and any(
            k in p.name.lower() for k in ("count", "qty", "quantity", "actual", "physical")
        ):
            qty_param_name = p.name
            break

    kwargs: dict[str, object] = {"batch_id": bid, qty_param_name: qty}
    if any(p.name == "reason" for p in params):
        kwargs["reason"] = reason

    result = method(**kwargs)
    batch_repo = getattr(service, "batch_repo", None)
    updated_batch = (
        batch_repo.get_by_id(bid)
        if batch_repo is not None and hasattr(batch_repo, "get_by_id")
        else None
    )
    updated_qty = (
        float(getattr(updated_batch, "quantity", qty) or 0.0)
        if updated_batch is not None
        else qty
    )
    return {
        "batch_id": bid,
        "counted_quantity": qty,
        "updated_quantity": updated_qty,
        "result": result,
    }


def render_reconcile_batch_section(
    service: object, batches: list[object] | None = None
) -> None:
    """Affiche le contr?le Streamlit permettant de r?concilier un lot avec un comptage physique."""
    import streamlit as st

    st.subheader("R?conciliation physique d'un lot")
    batch_list = list(batches) if batches is not None else []
    if not batch_list and hasattr(service, "batch_repo") and hasattr(service.batch_repo, "list_all"):
        batch_list = list(service.batch_repo.list_all())

    if not batch_list:
        st.info("Aucun lot disponible pour la r?conciliation.")
        return

    options: dict[str, tuple[int, float]] = {}
    for b in batch_list:
        bid = getattr(b, "id", None)
        if bid is None:
            continue
        code = getattr(b, "batch_code", f"Lot #{bid}")
        current_qty = float(getattr(b, "quantity", 0.0) or 0.0)
        options[f"#{bid} ? {code} (actuel : {current_qty:g})"] = (int(bid), current_qty)

    if not options:
        st.info("Aucun lot exploitable.")
        return

    selected_label = st.selectbox(
        "Lot ? r?concilier",
        list(options.keys()),
        key="reconcile_batch_select",
    )
    target_id, current_qty = options[selected_label]
    counted_val = st.number_input(
        "Quantit? physique constat?e",
        min_value=0.0,
        value=float(current_qty),
        step=1.0,
        key="reconcile_batch_counted_qty",
    )
    reason_val = st.text_input(
        "Motif de r?conciliation",
        value="R?conciliation inventaire Streamlit",
        key="reconcile_batch_reason",
    )
    if st.button("Valider la r?conciliation du lot", key="reconcile_batch_btn"):
        try:
            outcome = reconcile_batch_action(
                service,
                batch_id=target_id,
                counted_quantity=float(counted_val),
                reason=reason_val,
            )
            st.success(
                f"Lot #{outcome['batch_id']} r?concili? : "
                f"nouvelle quantit? = {float(outcome['updated_quantity']):g}."
            )
        except Exception as exc:
            st.error(f"?chec de la r?conciliation : {exc}")


def export_warehouse_snapshot_action(
    service: object,
    warehouse_id: int,
    within_days: int = 7,
) -> dict[str, object]:
    """Exporte l'?tat complet d'un entrep?t au format JSON pour l'interface Streamlit."""
    import inspect
    import json

    wid = int(warehouse_id)
    days = int(within_days)

    if hasattr(service, "warehouse_repo") and hasattr(service.warehouse_repo, "get_by_id"):
        wh = service.warehouse_repo.get_by_id(wid)
        if wh is None:
            raise ValueError(f"Entrep?t #{wid} introuvable.")

    method_name = None
    for candidate in (
        "export_full_warehouse_snapshot_json",
        "export_warehouse_snapshot_json",
        "export_warehouse_summary_json",
    ):
        if hasattr(service, candidate):
            method_name = candidate
            break

    if method_name is None:
        raise AttributeError("Aucune m?thode d'export JSON d'entrep?t disponible sur le service.")

    fn = getattr(service, method_name)
    sig = inspect.signature(fn)
    kwargs: dict[str, object] = {}
    if "warehouse_id" in sig.parameters:
        kwargs["warehouse_id"] = wid
    if "within_days" in sig.parameters:
        kwargs["within_days"] = days

    raw_export = fn(wid, **kwargs) if "warehouse_id" not in sig.parameters else fn(**kwargs)
    json_text = (
        raw_export
        if isinstance(raw_export, str)
        else json.dumps(raw_export, ensure_ascii=False, indent=2, default=str)
    )
    parsed_payload = json.loads(json_text)
    return {
        "warehouse_id": wid,
        "within_days": days,
        "json_text": json_text,
        "payload": parsed_payload,
    }


def render_export_warehouse_snapshot_section(
    service: object, warehouses: list[object] | None = None
) -> None:
    """Affiche le contr?le Streamlit permettant d'exporter l'?tat complet d'un entrep?t en JSON."""
    import streamlit as st

    st.subheader("Export complet d'entrep?t (JSON)")
    wh_list = list(warehouses) if warehouses is not None else []
    if not wh_list and hasattr(service, "warehouse_repo") and hasattr(service.warehouse_repo, "list_all"):
        wh_list = list(service.warehouse_repo.list_all())

    if not wh_list:
        st.info("Aucun entrep?t disponible pour l'export JSON.")
        return

    options: dict[str, int] = {}
    for wh in wh_list:
        wid = getattr(wh, "id", None)
        if wid is None:
            continue
        name = getattr(wh, "name", f"Entrep?t #{wid}")
        loc = getattr(wh, "location", "")
        suffix = f" ({loc})" if loc else ""
        options[f"#{wid} ? {name}{suffix}"] = int(wid)

    if not options:
        st.info("Aucun entrep?t exploitable.")
        return

    selected_label = st.selectbox(
        "Entrep?t ? exporter",
        list(options.keys()),
        key="export_wh_snapshot_select",
    )
    within_days_val = st.number_input(
        "Fen?tre d'expiration (jours)",
        min_value=0,
        value=7,
        step=1,
        key="export_wh_snapshot_within_days",
    )
    if st.button("G?n?rer l'export JSON complet", key="export_wh_snapshot_btn"):
        try:
            outcome = export_warehouse_snapshot_action(
                service,
                warehouse_id=options[selected_label],
                within_days=int(within_days_val),
            )
            json_str = str(outcome["json_text"])
            st.success(f"Snapshot JSON g?n?r? pour l'entrep?t #{outcome['warehouse_id']}.")
            st.code(json_str, language="json")
            st.download_button(
                label="T?l?charger le snapshot JSON",
                data=json_str,
                file_name=f"warehouse_{outcome['warehouse_id']}_snapshot.json",
                mime="application/json",
                key="export_wh_snapshot_download",
            )
        except Exception as exc:
            st.error(f"?chec de l'export JSON : {exc}")


def audit_warehouse_action(
    service: object,
    warehouse_id: int,
    threshold: float = 0.9,
    within_days: int = 7,
) -> dict[str, object]:
    """Ex?cute l'audit de conformit? d'un entrep?t pour l'interface Streamlit."""
    import inspect

    wid = int(warehouse_id)
    thresh = float(threshold)
    days = int(within_days)

    if hasattr(service, "warehouse_repo") and hasattr(service.warehouse_repo, "get_by_id"):
        wh = service.warehouse_repo.get_by_id(wid)
        if wh is None:
            raise ValueError(f"Entrep?t #{wid} introuvable.")

    fn = getattr(service, "audit_warehouse_compliance")
    sig = inspect.signature(fn)
    kwargs: dict[str, object] = {}
    if "warehouse_id" in sig.parameters:
        kwargs["warehouse_id"] = wid
    if "high_utilization_threshold" in sig.parameters:
        kwargs["high_utilization_threshold"] = thresh
    elif "threshold" in sig.parameters:
        kwargs["threshold"] = thresh
    if "within_days" in sig.parameters:
        kwargs["within_days"] = days

    raw_res = fn(wid, **kwargs) if "warehouse_id" not in sig.parameters else fn(**kwargs)
    audit_dict = dict(raw_res) if isinstance(raw_res, dict) else {"result": raw_res}
    return {
        "warehouse_id": wid,
        "threshold": thresh,
        "within_days": days,
        "audit": audit_dict,
    }


def render_audit_warehouse_section(
    service: object, warehouses: list[object] | None = None
) -> None:
    """Affiche le contr?le Streamlit permettant d'auditer la conformit? d'un entrep?t."""
    import streamlit as st

    st.subheader("Audit de conformit? d'un entrep?t")
    wh_list = list(warehouses) if warehouses is not None else []
    if not wh_list and hasattr(service, "warehouse_repo") and hasattr(service.warehouse_repo, "list_all"):
        wh_list = list(service.warehouse_repo.list_all())

    if not wh_list:
        st.info("Aucun entrep?t disponible pour l'audit.")
        return

    options: dict[str, int] = {}
    for wh in wh_list:
        wid = getattr(wh, "id", None)
        if wid is None:
            continue
        name = getattr(wh, "name", f"Entrep?t #{wid}")
        loc = getattr(wh, "location", "")
        suffix = f" ({loc})" if loc else ""
        options[f"#{wid} ? {name}{suffix}"] = int(wid)

    if not options:
        st.info("Aucun entrep?t exploitable.")
        return

    selected_label = st.selectbox(
        "Entrep?t ? auditer",
        list(options.keys()),
        key="audit_wh_select",
    )
    threshold_val = st.slider(
        "Seuil de saturation des zones",
        min_value=0.1,
        max_value=1.0,
        value=0.9,
        step=0.05,
        key="audit_wh_threshold",
    )
    within_days_val = st.number_input(
        "Fen?tre d'expiration (jours)",
        min_value=0,
        value=7,
        step=1,
        key="audit_wh_within_days",
    )
    if st.button("Lancer l'audit de conformit?", key="audit_wh_btn"):
        try:
            outcome = audit_warehouse_action(
                service,
                warehouse_id=options[selected_label],
                threshold=float(threshold_val),
                within_days=int(within_days_val),
            )
            audit_data = outcome["audit"]
            assert isinstance(audit_data, dict)
            st.success(
                f"Audit termin? pour l'entrep?t #{outcome['warehouse_id']} "
                f"(conforme : {audit_data.get('is_compliant')})."
            )
            st.json(audit_data)
        except Exception as exc:
            st.error(f"?chec de l'audit : {exc}")


def warehouse_report_action(
    service: object,
    warehouse_id: int,
    within_days: int = 7,
) -> dict[str, object]:
    """G?n?re et pr?pare le rapport d'inventaire d'un entrep?t pour l'interface Streamlit."""
    import inspect
    import json

    wid = int(warehouse_id)
    days = int(within_days)

    if hasattr(service, "warehouse_repo") and hasattr(service.warehouse_repo, "get_by_id"):
        wh = service.warehouse_repo.get_by_id(wid)
        if wh is None:
            raise ValueError(f"Entrep?t #{wid} introuvable.")

    report_text: str | None = None
    summary_obj: object = None

    for fmt_name in ("format_warehouse_report", "render_warehouse_report", "build_warehouse_report"):
        if hasattr(service, fmt_name):
            fn = getattr(service, fmt_name)
            sig = inspect.signature(fn)
            kwargs: dict[str, object] = {}
            if "warehouse_id" in sig.parameters:
                kwargs["warehouse_id"] = wid
            if "within_days" in sig.parameters:
                kwargs["within_days"] = days
            raw_fmt = fn(wid, **kwargs) if "warehouse_id" not in sig.parameters else fn(**kwargs)
            report_text = (
                raw_fmt
                if isinstance(raw_fmt, str)
                else json.dumps(raw_fmt, ensure_ascii=False, indent=2, default=str)
            )
            break

    for sum_name in (
        "get_warehouse_inventory_summary",
        "export_warehouse_summary_json",
        "get_warehouse_summary",
    ):
        if hasattr(service, sum_name):
            sfn = getattr(service, sum_name)
            ssig = inspect.signature(sfn)
            skwargs: dict[str, object] = {}
            if "warehouse_id" in ssig.parameters:
                skwargs["warehouse_id"] = wid
            if "within_days" in ssig.parameters:
                skwargs["within_days"] = days
            raw_sum = sfn(wid, **skwargs) if "warehouse_id" not in ssig.parameters else sfn(**skwargs)
            if isinstance(raw_sum, str):
                try:
                    summary_obj = json.loads(raw_sum)
                except Exception:
                    summary_obj = raw_sum
                if report_text is None:
                    report_text = raw_sum
            else:
                summary_obj = raw_sum
                if report_text is None:
                    if isinstance(raw_sum, dict):
                        report_lines = [f"Rapport entrep?t #{wid}"]
                        for k, v in raw_sum.items():
                            report_lines.append(f"- {k} : {v}")
                        report_text = chr(10).join(report_lines)
                    else:
                        report_text = str(raw_sum)
            break

    if report_text is None:
        raise AttributeError("Aucune m?thode de rapport ou synth?se d'entrep?t disponible sur le service.")

    return {
        "warehouse_id": wid,
        "within_days": days,
        "report_text": report_text,
        "summary": summary_obj,
    }


def render_warehouse_report_section(
    service: object, warehouses: list[object] | None = None
) -> None:
    """Affiche et permet d'exporter le rapport d'inventaire d'un entrep?t dans Streamlit."""
    import streamlit as st

    st.subheader("Rapport et export d'inventaire d'entrep?t")
    wh_list = list(warehouses) if warehouses is not None else []
    if not wh_list and hasattr(service, "warehouse_repo") and hasattr(service.warehouse_repo, "list_all"):
        wh_list = list(service.warehouse_repo.list_all())

    if not wh_list:
        st.info("Aucun entrep?t disponible pour le rapport d'inventaire.")
        return

    options: dict[str, int] = {}
    for wh in wh_list:
        wid = getattr(wh, "id", None)
        if wid is None:
            continue
        name = getattr(wh, "name", f"Entrep?t #{wid}")
        loc = getattr(wh, "location", "")
        suffix = f" ({loc})" if loc else ""
        options[f"#{wid} ? {name}{suffix}"] = int(wid)

    if not options:
        st.info("Aucun entrep?t exploitable.")
        return

    selected_label = st.selectbox(
        "Entrep?t du rapport",
        list(options.keys()),
        key="wh_report_select",
    )
    within_days_val = st.number_input(
        "Fen?tre d'expiration (jours)",
        min_value=0,
        value=7,
        step=1,
        key="wh_report_within_days",
    )
    if st.button("G?n?rer le rapport d'inventaire", key="wh_report_btn"):
        try:
            outcome = warehouse_report_action(
                service,
                warehouse_id=options[selected_label],
                within_days=int(within_days_val),
            )
            rep_text = str(outcome["report_text"])
            st.success(f"Rapport g?n?r? pour l'entrep?t #{outcome['warehouse_id']}.")
            st.code(rep_text, language="text")
            if isinstance(outcome.get("summary"), dict):
                st.json(outcome["summary"])
            st.download_button(
                label="T?l?charger le rapport d'inventaire",
                data=rep_text,
                file_name=f"warehouse_{outcome['warehouse_id']}_report.txt",
                mime="text/plain",
                key="wh_report_download",
            )
        except Exception as exc:
            st.error(f"?chec de la g?n?ration du rapport : {exc}")


def safe_delete_zone_action(service: object, zone_id: int) -> dict[str, object]:
    """Ex?cute la suppression s?curis?e d'une zone pour l'interface Streamlit."""
    zid = int(zone_id)
    service.safe_delete_zone(zid)  # type: ignore[attr-defined]
    zone_repo = getattr(service, "zone_repo", None)
    still_exists = (
        zone_repo.get_by_id(zid) is not None
        if zone_repo is not None and hasattr(zone_repo, "get_by_id")
        else False
    )
    return {
        "zone_id": zid,
        "deleted": not still_exists,
    }


def render_safe_delete_zone_section(
    service: object, zones: list[object] | None = None
) -> None:
    """Affiche le contr?le Streamlit permettant la suppression s?curis?e d'une zone."""
    import streamlit as st

    st.subheader("Suppression s?curis?e d'une zone")
    zone_list = list(zones) if zones is not None else []
    if not zone_list and hasattr(service, "zone_repo") and hasattr(service.zone_repo, "list_all"):
        zone_list = list(service.zone_repo.list_all())

    if not zone_list:
        st.info("Aucune zone disponible.")
        return

    options: dict[str, int] = {}
    for z in zone_list:
        zid = getattr(z, "id", None)
        if zid is None:
            continue
        code = getattr(z, "code", f"Zone #{zid}")
        wh_id = getattr(z, "warehouse_id", None)
        suffix = f" [entrep?t #{wh_id}]" if wh_id is not None else ""
        options[f"#{zid} ? {code}{suffix}"] = int(zid)

    if not options:
        st.info("Aucune zone exploitable.")
        return

    selected_label = st.selectbox(
        "Zone cible",
        list(options.keys()),
        key="safe_delete_zone_select",
    )
    if st.button("Supprimer la zone en s?curit?", key="safe_delete_zone_btn"):
        try:
            outcome = safe_delete_zone_action(service, options[selected_label])
            st.success(f"Zone #{outcome['zone_id']} supprim?e avec succ?s.")
        except Exception as exc:
            st.error(f"Suppression refus?e : {exc}")


def fefo_fifo_action(
    service: object,
    product_id: int,
    quantity: float,
    strategy: str = "FEFO",
    consume: bool = False,
    reason: str = "Allocation FEFO/FIFO Streamlit",
) -> dict[str, object]:
    """Planifie ou consomme du stock selon la strat?gie FEFO ou FIFO pour l'interface Streamlit."""
    import inspect

    pid = int(product_id)
    qty = float(quantity)
    strat = str(strategy).strip().upper()
    if strat not in {"FEFO", "FIFO"}:
        raise ValueError(f"Strat?gie non support?e : {strategy} (attendu FEFO ou FIFO).")
    if qty <= 0.0:
        raise ValueError("La quantit? ? allouer ou consommer doit ?tre strictement positive.")

    if hasattr(service, "product_repo") and hasattr(service.product_repo, "get_by_id"):
        prod = service.product_repo.get_by_id(pid)
        if prod is None:
            raise ValueError(f"Produit #{pid} introuvable.")

    public_methods = [
        name for name in dir(service)
        if not name.startswith("_")
        and callable(getattr(service, name, None))
        and any(tok in name.lower() for tok in ("fefo", "fifo", "alloc", "consume", "plan"))
    ]

    def _rank(name: str, for_consume: bool) -> tuple[int, str]:
        low = name.lower()
        score = 0
        if "fefo" in low or "fifo" in low:
            score += 20
        if "alloc" in low:
            score += 10
        if for_consume:
            if "consume" in low or "outbound" in low or "execute" in low:
                score += 15
            if "plan" in low or "preview" in low:
                score -= 10
        else:
            if "plan" in low or "preview" in low or "schedule" in low:
                score += 15
            if "consume" in low:
                score -= 10
        return (-score, name)

    ranked = sorted(public_methods, key=lambda n: _rank(n, consume))
    if not ranked:
        raise AttributeError("Aucune m?thode FEFO/FIFO disponible sur le service.")

    chosen_name = ranked[0]
    chosen_fn = getattr(service, chosen_name)
    sig = inspect.signature(chosen_fn)
    kwargs: dict[str, object] = {}

    for param_name, param in sig.parameters.items():
        if param_name == "self":
            continue
        low = param_name.lower()
        if "product" in low:
            kwargs[param_name] = pid
        elif "qty" in low or "quantity" in low or "amount" in low:
            kwargs[param_name] = qty
        elif "strat" in low or "policy" in low or "mode" in low or "method" in low or "order" in low:
            kwargs[param_name] = strat
        elif "reason" in low or "note" in low:
            kwargs[param_name] = reason
        elif "consume" in low:
            kwargs[param_name] = bool(consume)
        elif param.default is inspect.Parameter.empty and low == "strategy":
            kwargs[param_name] = strat

    raw_res = chosen_fn(**kwargs)

    return {
        "product_id": pid,
        "quantity": qty,
        "strategy": strat,
        "consumed": bool(consume),
        "method": chosen_name,
        "result": raw_res,
    }
def render_fefo_fifo_section(
    service: object, products: list[object] | None = None
) -> None:
    """Affiche le contr?le Streamlit d'allocation et de consommation FEFO/FIFO."""
    import streamlit as st

    st.subheader("Allocation et consommation FEFO / FIFO")
    prod_list = list(products) if products is not None else []
    if not prod_list and hasattr(service, "product_repo") and hasattr(service.product_repo, "list_all"):
        prod_list = list(service.product_repo.list_all())

    if not prod_list:
        st.info("Aucun produit disponible pour l'allocation FEFO/FIFO.")
        return

    options: dict[str, int] = {}
    for p in prod_list:
        pid = getattr(p, "id", None)
        if pid is None:
            continue
        sku = getattr(p, "sku", "")
        name = getattr(p, "name", f"Produit #{pid}")
        label = f"#{pid} ? {sku} ? {name}" if sku else f"#{pid} ? {name}"
        options[label] = int(pid)

    if not options:
        st.info("Aucun produit exploitable.")
        return

    selected_label = st.selectbox(
        "Produit cible",
        list(options.keys()),
        key="fefo_fifo_product_select",
    )
    strategy_val = st.selectbox(
        "Strat?gie de sortie",
        ["FEFO", "FIFO"],
        key="fefo_fifo_strategy_select",
    )
    qty_val = st.number_input(
        "Quantit? ? allouer ou consommer",
        min_value=0.1,
        value=10.0,
        step=1.0,
        key="fefo_fifo_qty_input",
    )
    consume_val = st.checkbox(
        "Consommer imm?diatement le stock (sinon planifier uniquement)",
        value=False,
        key="fefo_fifo_consume_checkbox",
    )
    reason_val = st.text_input(
        "Motif d'op?ration",
        value="Sortie FEFO/FIFO Streamlit",
        key="fefo_fifo_reason_input",
    )

    if st.button("Ex?cuter FEFO / FIFO", key="fefo_fifo_exec_btn"):
        try:
            outcome = fefo_fifo_action(
                service,
                product_id=options[selected_label],
                quantity=float(qty_val),
                strategy=str(strategy_val),
                consume=bool(consume_val),
                reason=reason_val,
            )
            mode_label = "consommation" if outcome["consumed"] else "planification"
            st.success(
                f"{outcome['strategy']} ({mode_label}) ex?cut?e pour le produit "
                f"#{outcome['product_id']} ({float(outcome['quantity']):g})."
            )
            res_obj = outcome["result"]
            if isinstance(res_obj, (dict, list)):
                st.json(res_obj)
            else:
                st.write(res_obj)
        except Exception as exc:
            st.error(f"?chec de l'op?ration FEFO/FIFO : {exc}")
# === N_LOGI_PRO_CONSOLIDATED_BUSINESS_ACTIONS ===
from datetime import datetime as _dt_utc, timedelta as _td_utc, timezone as _tz_utc
from sqlalchemy import select as _sa_select
from n_logi_pro.infrastructure import repositories_sqlite as _repo_sqlite


def _resolve_sqlite_db_path(db_path: str | Path | None = None) -> str:
    if db_path is not None and str(db_path).strip():
        return str(db_path).strip()
    try:
        import streamlit as _st_mod
        for key in ("db_path", "sqlite_db_path", "database_path", "current_db_path"):
            val = getattr(_st_mod, "session_state", {}).get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    except Exception:
        pass
    return "n_logi_pro.db"


def apply_batch_adjustment_with_trace(
    db_path: str | Path,
    batch_id: int,
    delta: float | None = None,
    new_quantity: float | None = None,
    reason: str = "ui-adjustment",
) -> dict[str, object]:
    """Ajuste la quantit? d'un lot et enregistre un mouvement de tra?abilit?."""
    import inspect

    if delta is None and new_quantity is None:
        raise ValueError("Sp?cifiez delta ou new_quantity.")
    if delta is not None and new_quantity is not None:
        raise ValueError("Sp?cifiez uniquement delta ou new_quantity.")

    clean_reason = reason.strip() if reason and reason.strip() else "ui-adjustment"
    db_mgr = _repo_sqlite.DatabaseManager(str(db_path))
    engine = db_mgr.get_engine()
    _repo_sqlite.Base.metadata.create_all(bind=engine)
    session_maker = db_mgr.get_session_maker()

    mv_orm = getattr(_repo_sqlite, "StockMovementORM", None)
    if mv_orm is None:
        for attr_name in dir(_repo_sqlite):
            if "MovementORM" in attr_name:
                mv_orm = getattr(_repo_sqlite, attr_name)
                break

    try:
        with session_maker() as session:
            batch_orm = session.get(_repo_sqlite.StockBatchORM, int(batch_id))
            if batch_orm is None:
                raise ValueError(f"Lot #{batch_id} introuvable.")

            prev_qty = round(float(getattr(batch_orm, "quantity", 0.0) or 0.0), 6)
            res_qty = round(float(getattr(batch_orm, "reserved_quantity", 0.0) or 0.0), 6)

            if new_quantity is not None:
                target_qty = round(float(new_quantity), 6)
                adj_delta = round(target_qty - prev_qty, 6)
            else:
                adj_delta = round(float(delta), 6)  # type: ignore[arg-type]
                target_qty = round(prev_qty + adj_delta, 6)

            if target_qty < -1e-9:
                raise ValueError("La quantit? r?sultante ne peut pas ?tre n?gative.")
            if target_qty < 0.0:
                target_qty = 0.0
            if target_qty + 1e-9 < res_qty:
                raise ValueError("Quantit? inf?rieure ? la quantit? r?serv?e.")

            b_zid = getattr(batch_orm, "zone_id", None)
            if b_zid is not None and adj_delta > 1e-9:
                z_orm = session.get(_repo_sqlite.StorageZoneORM, int(b_zid))
                if z_orm is not None:
                    z_dom = _repo_sqlite._zone_to_domain(z_orm) if hasattr(_repo_sqlite, "_zone_to_domain") else z_orm
                    max_cap = float(getattr(z_dom, "max_capacity_kg", 0.0) or 0.0)
                    if max_cap > 0.0:
                        zone_batches = list(
                            session.scalars(
                                _sa_select(_repo_sqlite.StockBatchORM).where(
                                    _repo_sqlite.StockBatchORM.zone_id == int(b_zid)
                                )
                            ).all()
                        )
                        cur_load = sum(float(getattr(zb, "quantity", 0.0) or 0.0) for zb in zone_batches)
                        if (cur_load + adj_delta) > (max_cap + 1e-9):
                            raise ValueError("Capacit? maximale de la zone d?pass?e.")

            b_id_val = int(getattr(batch_orm, "id"))
            b_code_val = str(getattr(batch_orm, "batch_code", "") or "")
            batch_orm.quantity = target_qty
            movement_recorded = False

            if mv_orm is not None and abs(adj_delta) > 1e-9:
                cols = getattr(getattr(mv_orm, "__table__", None), "columns", None)
                col_names = set(cols.keys()) if cols is not None else set(inspect.signature(mv_orm).parameters.keys())
                mv_kwargs: dict[str, object] = {}
                if "batch_id" in col_names:
                    mv_kwargs["batch_id"] = b_id_val
                if "movement_type" in col_names:
                    mv_kwargs["movement_type"] = "adjustment"
                elif "type" in col_names:
                    mv_kwargs["type"] = "adjustment"
                if "quantity" in col_names:
                    mv_kwargs["quantity"] = abs(adj_delta) if "movement_type" in col_names else adj_delta
                if "delta" in col_names:
                    mv_kwargs["delta"] = adj_delta
                if "reason" in col_names:
                    mv_kwargs["reason"] = clean_reason
                elif "note" in col_names:
                    mv_kwargs["note"] = clean_reason
                if "created_at" in col_names:
                    mv_kwargs["created_at"] = _dt_utc.now(_tz_utc.utc)
                elif "timestamp" in col_names:
                    mv_kwargs["timestamp"] = _dt_utc.now(_tz_utc.utc)
                session.add(mv_orm(**mv_kwargs))
                movement_recorded = True

            session.commit()
            return {
                "batch_id": b_id_val,
                "batch_code": b_code_val,
                "previous_quantity": prev_qty,
                "new_quantity": target_qty,
                "delta": adj_delta,
                "reason": clean_reason,
                "movement_recorded": movement_recorded,
            }
    finally:
        try:
            engine.dispose()
        except Exception:
            pass


def query_expiring_batches_ui(
    db_path: str | Path,
    within_days: int = 7,
    only_expired: bool = False,
    warehouse_id: int | None = None,
) -> list[dict[str, object]]:
    """Retourne les lots expir?s ou arrivant ? expiration sous X jours."""
    if int(within_days) < 0:
        raise ValueError("within_days doit ?tre sup?rieur ou ?gal ? 0.")

    db_mgr = _repo_sqlite.DatabaseManager(str(db_path))
    engine = db_mgr.get_engine()
    _repo_sqlite.Base.metadata.create_all(bind=engine)
    session_maker = db_mgr.get_session_maker()
    norm_fn = getattr(_repo_sqlite, "_normalize_utc", None)
    now_utc = _dt_utc.now(_tz_utc.utc)
    cutoff_utc = now_utc if only_expired else (now_utc + _td_utc(days=int(within_days)))

    def _as_utc(val: object) -> _dt_utc | None:
        if val is None:
            return None
        if callable(norm_fn):
            out = norm_fn(val)
            if isinstance(out, _dt_utc):
                return out if out.tzinfo is not None else out.replace(tzinfo=_tz_utc.utc)
        if isinstance(val, _dt_utc):
            return val if val.tzinfo is not None else val.replace(tzinfo=_tz_utc.utc)
        if isinstance(val, str) and val.strip():
            parsed = _dt_utc.fromisoformat(val.strip())
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=_tz_utc.utc)
        return None

    try:
        with session_maker() as session:
            zones = list(session.scalars(_sa_select(_repo_sqlite.StorageZoneORM)).all())
            zone_wh: dict[int, int] = {}
            zone_code: dict[int, str] = {}
            for z in zones:
                if getattr(z, "id", None) is not None:
                    zid = int(z.id)
                    if getattr(z, "warehouse_id", None) is not None:
                        zone_wh[zid] = int(z.warehouse_id)
                    zone_code[zid] = str(getattr(z, "code", "") or "")

            batches = list(session.scalars(_sa_select(_repo_sqlite.StockBatchORM)).all())
            rows: list[dict[str, object]] = []
            for b in batches:
                exp_dt = _as_utc(getattr(b, "expires_at", None))
                if exp_dt is None or exp_dt > cutoff_utc:
                    continue
                b_zid = int(b.zone_id) if getattr(b, "zone_id", None) is not None else None
                b_wid = zone_wh.get(b_zid) if b_zid is not None else None
                if warehouse_id is not None and b_wid != int(warehouse_id):
                    continue
                is_exp = bool(exp_dt <= now_utc)
                days_rem = round((exp_dt - now_utc).total_seconds() / 86400.0, 2)
                rows.append({
                    "batch_id": int(b.id) if getattr(b, "id", None) is not None else None,
                    "batch_code": getattr(b, "batch_code", None),
                    "zone_id": b_zid,
                    "zone_code": zone_code.get(b_zid) if b_zid is not None else None,
                    "warehouse_id": b_wid,
                    "quantity": float(getattr(b, "quantity", 0.0) or 0.0),
                    "expired": is_exp,
                    "days_remaining": days_rem,
                    "expires_at": exp_dt.isoformat(),
                })
            rows.sort(key=lambda r: (str(r["expires_at"]), int(r["batch_id"] or 0)))
            return rows
    finally:
        try:
            engine.dispose()
        except Exception:
            pass


def search_batches_ui(
    db_path: str | Path,
    batch_code_query: str = "",
    sku_query: str = "",
    zone_code_query: str = "",
    min_available: float = 0.0,
    exclude_expired: bool = False,
) -> list[dict[str, object]]:
    """Recherche multi-crit?res de lots."""
    if float(min_available) < 0.0:
        raise ValueError("min_available doit ?tre sup?rieur ou ?gal ? 0.")

    db_mgr = _repo_sqlite.DatabaseManager(str(db_path))
    engine = db_mgr.get_engine()
    _repo_sqlite.Base.metadata.create_all(bind=engine)
    session_maker = db_mgr.get_session_maker()
    norm_fn = getattr(_repo_sqlite, "_normalize_utc", None)
    now_utc = _dt_utc.now(_tz_utc.utc)
    prod_orm = getattr(_repo_sqlite, "ProductORM", None)

    q_code = batch_code_query.strip().lower()
    q_sku = sku_query.strip().lower()
    q_zcode = zone_code_query.strip().lower()

    try:
        with session_maker() as session:
            zones_map: dict[int, object] = {}
            for z in session.scalars(_sa_select(_repo_sqlite.StorageZoneORM)).all():
                z_dom = _repo_sqlite._zone_to_domain(z) if hasattr(_repo_sqlite, "_zone_to_domain") else z
                if getattr(z_dom, "id", None) is not None:
                    zones_map[int(z_dom.id)] = z_dom

            prods_map: dict[int, object] = {}
            if prod_orm is not None:
                for p in session.scalars(_sa_select(prod_orm)).all():
                    if getattr(p, "id", None) is not None:
                        prods_map[int(p.id)] = p

            out: list[dict[str, object]] = []
            for b in session.scalars(_sa_select(_repo_sqlite.StockBatchORM)).all():
                b_code = str(getattr(b, "batch_code", "") or "")
                if q_code and q_code not in b_code.lower():
                    continue
                b_pid = int(b.product_id) if getattr(b, "product_id", None) is not None else None
                b_zid = int(b.zone_id) if getattr(b, "zone_id", None) is not None else None
                p_obj = prods_map.get(b_pid) if b_pid is not None else None
                z_obj = zones_map.get(b_zid) if b_zid is not None else None
                p_sku = str(getattr(p_obj, "sku", "") or "") if p_obj is not None else ""
                z_code = str(getattr(z_obj, "code", "") or "") if z_obj is not None else ""
                if q_sku and q_sku not in p_sku.lower():
                    continue
                if q_zcode and q_zcode not in z_code.lower():
                    continue

                exp_raw = getattr(b, "expires_at", None)
                exp_dt: _dt_utc | None = None
                if exp_raw is not None:
                    if callable(norm_fn):
                        tmp_dt = norm_fn(exp_raw)
                        if isinstance(tmp_dt, _dt_utc):
                            exp_dt = tmp_dt if tmp_dt.tzinfo is not None else tmp_dt.replace(tzinfo=_tz_utc.utc)
                    elif isinstance(exp_raw, _dt_utc):
                        exp_dt = exp_raw if exp_raw.tzinfo is not None else exp_raw.replace(tzinfo=_tz_utc.utc)
                is_exp = bool(exp_dt is not None and exp_dt <= now_utc)
                if exclude_expired and is_exp:
                    continue

                qty = float(getattr(b, "quantity", 0.0) or 0.0)
                res_qty = float(getattr(b, "reserved_quantity", 0.0) or 0.0)
                avail_qty = max(0.0, round(qty - res_qty, 6))
                if (avail_qty + 1e-9) < float(min_available):
                    continue

                out.append({
                    "batch_id": int(b.id) if getattr(b, "id", None) is not None else None,
                    "batch_code": b_code,
                    "sku": p_sku,
                    "zone_code": z_code,
                    "quantity": qty,
                    "reserved_quantity": res_qty,
                    "available_quantity": avail_qty,
                    "expired": is_exp,
                })
            return out
    finally:
        try:
            engine.dispose()
        except Exception:
            pass


def audit_reservations_and_capacity_ui(
    db_path: str | Path,
    warehouse_id: int | None = None,
) -> dict[str, object]:
    """Audite la coh?rence des r?servations et capacit?s de zones."""
    db_mgr = _repo_sqlite.DatabaseManager(str(db_path))
    engine = db_mgr.get_engine()
    _repo_sqlite.Base.metadata.create_all(bind=engine)
    session_maker = db_mgr.get_session_maker()
    norm_fn = getattr(_repo_sqlite, "_normalize_utc", None)
    now_utc = _dt_utc.now(_tz_utc.utc)

    try:
        with session_maker() as session:
            z_stmt = _sa_select(_repo_sqlite.StorageZoneORM)
            if warehouse_id is not None:
                z_stmt = z_stmt.where(_repo_sqlite.StorageZoneORM.warehouse_id == int(warehouse_id))
            zones_dom = []
            allowed_zids: set[int] = set()
            for z in session.scalars(z_stmt).all():
                z_dom = _repo_sqlite._zone_to_domain(z) if hasattr(_repo_sqlite, "_zone_to_domain") else z
                zones_dom.append(z_dom)
                if getattr(z_dom, "id", None) is not None:
                    allowed_zids.add(int(z_dom.id))

            batches = list(session.scalars(_sa_select(_repo_sqlite.StockBatchORM)).all())
            load_map: dict[int, float] = {}
            res_issues: list[dict[str, object]] = []
            for b in batches:
                b_zid = int(b.zone_id) if getattr(b, "zone_id", None) is not None else None
                if warehouse_id is not None and (b_zid is None or b_zid not in allowed_zids):
                    continue
                qty = float(getattr(b, "quantity", 0.0) or 0.0)
                res_qty = float(getattr(b, "reserved_quantity", 0.0) or 0.0)
                if b_zid is not None:
                    load_map[b_zid] = round(load_map.get(b_zid, 0.0) + qty, 6)
                exp_raw = getattr(b, "expires_at", None)
                exp_dt: _dt_utc | None = None
                if exp_raw is not None:
                    if callable(norm_fn):
                        tmp_dt = norm_fn(exp_raw)
                        if isinstance(tmp_dt, _dt_utc):
                            exp_dt = tmp_dt if tmp_dt.tzinfo is not None else tmp_dt.replace(tzinfo=_tz_utc.utc)
                    elif isinstance(exp_raw, _dt_utc):
                        exp_dt = exp_raw if exp_raw.tzinfo is not None else exp_raw.replace(tzinfo=_tz_utc.utc)
                is_exp = bool(exp_dt is not None and exp_dt <= now_utc)
                if res_qty < -1e-9 or res_qty > (qty + 1e-9) or (is_exp and res_qty > 1e-9):
                    res_issues.append({
                        "batch_id": int(b.id) if getattr(b, "id", None) is not None else None,
                        "batch_code": getattr(b, "batch_code", None),
                        "quantity": qty,
                        "reserved_quantity": res_qty,
                    })

            cap_issues: list[dict[str, object]] = []
            for z_dom in zones_dom:
                zid = int(z_dom.id) if getattr(z_dom, "id", None) is not None else None
                max_cap = float(getattr(z_dom, "max_capacity_kg", 0.0) or 0.0)
                cur_load = float(load_map.get(zid, 0.0)) if zid is not None else 0.0
                if cur_load > (max_cap + 1e-9):
                    cap_issues.append({
                        "zone_id": zid,
                        "code": getattr(z_dom, "code", None),
                        "load_kg": cur_load,
                        "max_capacity_kg": max_cap,
                    })

            total = len(res_issues) + len(cap_issues)
            return {
                "ok": total == 0,
                "issue_count": total,
                "reservation_issues": res_issues,
                "capacity_issues": cap_issues,
            }
    finally:
        try:
            engine.dispose()
        except Exception:
            pass


def render_business_action_sections(db_path: str | Path | None = None) -> None:
    """Rend les sections d'actions consolid?es dans l'interface Streamlit."""
    import streamlit as st

    resolved_db = _resolve_sqlite_db_path(db_path)
    st.divider()
    st.subheader("Actions op?rationnelles consolid?es (Lots, P?remption, Recherche & Audit)")

    tabs = st.tabs([
        "Ajustement quantit? lot",
        "Lots expir?s / proches",
        "Recherche lots",
        "Audit r?servations & capacit?s",
    ])

    with tabs[0]:
        st.caption("Ajuster la quantit? d'un lot avec enregistrement de mouvement.")
        c1, c2, c3 = st.columns(3)
        b_id_val = int(c1.number_input("ID du lot", min_value=1, step=1, value=1, key="ui_adj_batch_id"))
        delta_val = float(c2.number_input("Delta quantit?", step=1.0, value=0.0, key="ui_adj_delta"))
        reason_val = str(c3.text_input("Motif", value="ajustement-ui", key="ui_adj_reason"))
        if st.button("Appliquer l'ajustement", key="ui_adj_submit"):
            try:
                res = apply_batch_adjustment_with_trace(
                    db_path=resolved_db,
                    batch_id=b_id_val,
                    delta=delta_val,
                    reason=reason_val,
                )
                st.success(f"Lot #{res['batch_id']} ajust? : {res['previous_quantity']} -> {res['new_quantity']}")
            except Exception as exc:
                st.error(str(exc))

    with tabs[1]:
        st.caption("Lister les lots expir?s ou arrivant ? expiration sous X jours.")
        w_days = int(st.number_input("Fen?tre (jours)", min_value=0, step=1, value=7, key="ui_exp_within_days"))
        only_exp = bool(st.checkbox("Uniquement expir?s", value=False, key="ui_exp_only_expired"))
        if st.button("Lister les lots concern?s", key="ui_exp_submit"):
            try:
                items = query_expiring_batches_ui(
                    db_path=resolved_db,
                    within_days=w_days,
                    only_expired=only_exp,
                )
                st.dataframe(items, use_container_width=True)
            except Exception as exc:
                st.error(str(exc))

    with tabs[2]:
        st.caption("Rechercher des lots par code, SKU, zone ou disponibilit?.")
        sc1, sc2, sc3 = st.columns(3)
        q_code = str(sc1.text_input("Code lot contient", value="", key="ui_srch_code"))
        q_sku = str(sc2.text_input("SKU contient", value="", key="ui_srch_sku"))
        q_zone = str(sc3.text_input("Code zone contient", value="", key="ui_srch_zone"))
        min_av = float(st.number_input("Disponibilit? minimale", min_value=0.0, step=1.0, value=0.0, key="ui_srch_min_av"))
        no_exp = bool(st.checkbox("Exclure les lots expir?s", value=False, key="ui_srch_no_exp"))
        if st.button("Rechercher les lots", key="ui_srch_submit"):
            try:
                found = search_batches_ui(
                    db_path=resolved_db,
                    batch_code_query=q_code,
                    sku_query=q_sku,
                    zone_code_query=q_zone,
                    min_available=min_av,
                    exclude_expired=no_exp,
                )
                st.dataframe(found, use_container_width=True)
            except Exception as exc:
                st.error(str(exc))

    with tabs[3]:
        st.caption("V?rifier les anomalies de r?servation et d?passements de capacit? de zone.")
        wh_filter_raw = int(st.number_input("ID entrep?t (0 = tous)", min_value=0, step=1, value=0, key="ui_aud_wh_id"))
        wh_filter = wh_filter_raw if wh_filter_raw > 0 else None
        if st.button("Lancer l'audit", key="ui_aud_submit"):
            try:
                rep = audit_reservations_and_capacity_ui(db_path=resolved_db, warehouse_id=wh_filter)
                st.json(rep)
            except Exception as exc:
                st.error(str(exc))


if __name__ != "__main__":
    try:
        render_business_action_sections()
    except Exception:
        pass


def _auto_render_consolidated_sections() -> None:
    try:
        import streamlit as _st_hook
        if getattr(_st_hook, 'runtime', None) and getattr(_st_hook.runtime, 'exists', lambda: False)():
            render_business_action_sections(_resolve_sqlite_db_path())
    except Exception:
        pass
