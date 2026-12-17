from __future__ import annotations

from pathlib import Path

from n_logi_pro.domain.services import StockService
from n_logi_pro.infrastructure.repositories_sqlite import (
    Base,
    ProductRepositoryImpl,
    StockBatchRepositoryImpl,
    StockMovementRepositoryImpl,
    StorageZoneRepositoryImpl,
    WarehouseRepositoryImpl,
)

try:
    import typer
except ImportError:  # pragma: no cover
    typer = None  # type: ignore[assignment]


def build_service(db_path: str | Path) -> StockService:
    db_file = str(db_path)
    wh_repo = WarehouseRepositoryImpl(db_file)
    Base.metadata.create_all(bind=wh_repo.db_manager.get_engine())
    return StockService(
        warehouse_repo=wh_repo,
        zone_repo=StorageZoneRepositoryImpl(db_file),
        product_repo=ProductRepositoryImpl(db_file),
        batch_repo=StockBatchRepositoryImpl(db_file),
        movement_repo=StockMovementRepositoryImpl(db_file),
    )


def _build_cli_stock_service(db_path: str | Path | None = None) -> StockService:
    target_db = db_path if db_path is not None else Path("n_logi_pro.db")
    return build_service(target_db)


if typer is not None:
    app = typer.Typer(name="n-logi-pro", help="CLI de gestion logistique et d'inventaire n_logi_pro.")

    @app.command()
    def report(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int = typer.Option(..., "--warehouse-id", help="Identifiant de l'entrep?t"),
        within_days: int = typer.Option(7, "--within-days", help="Fen?tre d'alerte d'expiration en jours"),
    ) -> None:
        service = build_service(db_path)
        typer.echo(service.format_warehouse_inventory_report(warehouse_id, within_days=within_days))

    @app.command()
    def summary_json(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int = typer.Option(..., "--warehouse-id", help="Identifiant de l'entrep?t"),
        within_days: int = typer.Option(7, "--within-days", help="Fen?tre d'alerte d'expiration en jours"),
    ) -> None:
        service = build_service(db_path)
        typer.echo(service.export_warehouse_summary_json(warehouse_id, within_days=within_days))

    @app.command()
    def audit(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int = typer.Option(..., "--warehouse-id", help="Identifiant de l'entrep?t"),
        threshold: float = typer.Option(0.9, "--threshold", help="Seuil de saturation des zones (0 < seuil <= 1)"),
    ) -> None:
        service = build_service(db_path)
        res = service.audit_warehouse_compliance(warehouse_id, high_utilization_threshold=threshold)
        typer.echo(
            f"Conforme : {res['is_compliant']} | Expir?s : {res['expired_batch_count']} | Zones satur?es : {len(res['saturated_zones'])}"
        )

    @app.command("safe-delete-batch")
    def safe_delete_batch_cmd(
        batch_id: int = typer.Argument(..., help="Identifiant du lot ? supprimer."),
        db: Path | None = typer.Option(None, "--db", help="Chemin du fichier SQLite."),
    ) -> None:
        """Supprime un lot uniquement s'il est vide et sans r?servation active."""
        try:
            service = _build_cli_stock_service(db)
            service.safe_delete_batch(int(batch_id))
            typer.echo(f"Lot #{int(batch_id)} supprim? avec succ?s.")
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc

    @app.command("safe-delete-zone")
    def safe_delete_zone_cmd(
        zone_id: int = typer.Argument(..., help="Identifiant de la zone ? supprimer."),
        db: Path | None = typer.Option(None, "--db", help="Chemin du fichier SQLite."),
    ) -> None:
        """Supprime une zone uniquement si elle ne contient plus de lots ni de r?servations."""
        try:
            service = _build_cli_stock_service(db)
            service.safe_delete_zone(int(zone_id))
            typer.echo(f"Zone #{int(zone_id)} supprim?e avec succ?s.")
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc

    @app.command("safe-delete-product")
    def safe_delete_product_cmd(
        product_id: int = typer.Argument(..., help="Identifiant du produit ? supprimer."),
        db: Path | None = typer.Option(None, "--db", help="Chemin du fichier SQLite."),
    ) -> None:
        """Supprime un produit uniquement si aucun lot n'y est rattach?."""
        try:
            service = _build_cli_stock_service(db)
            service.safe_delete_product(int(product_id))
            typer.echo(f"Produit #{int(product_id)} supprim? avec succ?s.")
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc

    @app.command("safe-delete-warehouse")
    def safe_delete_warehouse_cmd(
        warehouse_id: int = typer.Argument(..., help="Identifiant de l'entrep?t ? supprimer."),
        db: Path | None = typer.Option(None, "--db", help="Chemin du fichier SQLite."),
    ) -> None:
        """Supprime un entrep?t uniquement s'il n'a plus de zones ni de lots rattach?s."""
        try:
            service = _build_cli_stock_service(db)
            service.safe_delete_warehouse(int(warehouse_id))
            typer.echo(f"Entrep?t #{int(warehouse_id)} supprim? avec succ?s.")
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc

    @app.command("release-all-reservations")
    def release_all_reservations_cmd(
        batch_id: int = typer.Argument(..., help="Identifiant du lot dont lib?rer les r?servations."),
        db: Path | None = typer.Option(None, "--db", help="Chemin du fichier SQLite."),
    ) -> None:
        """Lib?re toutes les r?servations actives rattach?es ? un lot."""
        try:
            service = _build_cli_stock_service(db)
            released = service.release_all_reservations_for_batch(int(batch_id))
            typer.echo(f"R?servations lib?r?es pour le lot #{int(batch_id)} : {float(released):g}.")
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc


    @app.command("export-snapshot")
    def export_snapshot_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int = typer.Option(..., "--warehouse-id", help="Identifiant de l'entrep?t"),
        within_days: int = typer.Option(7, "--within-days", help="Fen?tre d'expiration en jours"),
        output: Path | None = typer.Option(None, "--output", help="Fichier JSON de sortie optionnel"),
    ) -> None:
        """Exporte l'?tat complet d'un entrep?t au format JSON."""
        try:
            service = build_service(db_path)
            payload = service.export_warehouse_summary_json(int(warehouse_id), within_days=within_days)
            rendered = payload if isinstance(payload, str) else str(payload)
            if output is not None:
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(rendered, encoding="utf-8")
            typer.echo(rendered)
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc


    @app.command("export-movements-csv")
    def export_movements_csv_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int | None = typer.Option(None, "--warehouse-id", help="Filtrer par identifiant d'entrep?t"),
        batch_id: int | None = typer.Option(None, "--batch-id", help="Filtrer par identifiant de lot"),
        output: Path | None = typer.Option(None, "--output", help="Fichier CSV de sortie optionnel"),
    ) -> None:
        """Exporte les mouvements de stock au format CSV."""
        import csv
        import inspect
        import io

        try:
            service = build_service(db_path)

            if warehouse_id is not None and hasattr(service, "warehouse_repo") and hasattr(service.warehouse_repo, "get_by_id"):
                wh = service.warehouse_repo.get_by_id(int(warehouse_id))
                if wh is None:
                    raise ValueError(f"Entrep?t #{int(warehouse_id)} introuvable.")

            if batch_id is not None and hasattr(service, "batch_repo") and hasattr(service.batch_repo, "get_by_id"):
                b = service.batch_repo.get_by_id(int(batch_id))
                if b is None:
                    raise ValueError(f"Lot #{int(batch_id)} introuvable.")

            for method_name in ("export_movements_csv", "export_warehouse_movements_csv"):
                if hasattr(service, method_name):
                    fn = getattr(service, method_name)
                    sig = inspect.signature(fn)
                    kwargs: dict[str, object] = {}
                    if "warehouse_id" in sig.parameters and warehouse_id is not None:
                        kwargs["warehouse_id"] = int(warehouse_id)
                    if "batch_id" in sig.parameters and batch_id is not None:
                        kwargs["batch_id"] = int(batch_id)
                    rendered = str(fn(**kwargs))
                    if output is not None:
                        output.parent.mkdir(parents=True, exist_ok=True)
                        output.write_text(rendered, encoding="utf-8")
                    typer.echo(rendered)
                    return

            movements: list[object] = []
            if batch_id is not None and hasattr(service, "get_batch_movement_history"):
                movements = list(service.get_batch_movement_history(int(batch_id)))
            elif hasattr(service, "movement_repo") and hasattr(service.movement_repo, "list_all"):
                movements = list(service.movement_repo.list_all())

            if batch_id is not None:
                movements = [m for m in movements if getattr(m, "batch_id", None) == int(batch_id)]

            if warehouse_id is not None and hasattr(service, "batch_repo") and hasattr(service, "zone_repo"):
                zones = service.zone_repo.list_all() if hasattr(service.zone_repo, "list_all") else []
                wh_zone_ids = {
                    int(z.id) for z in zones
                    if getattr(z, "id", None) is not None and getattr(z, "warehouse_id", None) == int(warehouse_id)
                }
                batches = service.batch_repo.list_all() if hasattr(service.batch_repo, "list_all") else []
                allowed_batch_ids = {
                    int(b.id) for b in batches
                    if getattr(b, "id", None) is not None and getattr(b, "zone_id", None) in wh_zone_ids
                }
                movements = [
                    m for m in movements
                    if getattr(m, "batch_id", None) is not None and int(getattr(m, "batch_id")) in allowed_batch_ids
                ]

            buf = io.StringIO()
            fieldnames = ["id", "batch_id", "movement_type", "quantity", "created_at", "reason"]
            writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            for m in movements:
                reason_val = getattr(m, "reason", None)
                if reason_val is None:
                    reason_val = getattr(m, "note", "")
                created_val = getattr(m, "created_at", None) or getattr(m, "timestamp", "")
                writer.writerow(
                    {
                        "id": getattr(m, "id", ""),
                        "batch_id": getattr(m, "batch_id", ""),
                        "movement_type": getattr(m, "movement_type", getattr(m, "type", "")),
                        "quantity": getattr(m, "quantity", ""),
                        "created_at": created_val,
                        "reason": reason_val or "",
                    }
                )

            rendered = buf.getvalue()
            if output is not None:
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(rendered, encoding="utf-8")
            typer.echo(rendered)
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
    def export_movements_csv_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int | None = typer.Option(None, "--warehouse-id", help="Filtrer par identifiant d'entrep?t"),
        batch_id: int | None = typer.Option(None, "--batch-id", help="Filtrer par identifiant de lot"),
        output: Path | None = typer.Option(None, "--output", help="Fichier CSV de sortie optionnel"),
    ) -> None:
        """Exporte les mouvements de stock au format CSV."""
        import csv
        import inspect
        import io

        try:
            service = build_service(db_path)

            if warehouse_id is not None and hasattr(service, "warehouse_repo") and hasattr(service.warehouse_repo, "get_by_id"):
                wh = service.warehouse_repo.get_by_id(int(warehouse_id))
                if wh is None:
                    raise ValueError(f"Entrep?t #{int(warehouse_id)} introuvable.")

            if batch_id is not None and hasattr(service, "batch_repo") and hasattr(service.batch_repo, "get_by_id"):
                b = service.batch_repo.get_by_id(int(batch_id))
                if b is None:
                    raise ValueError(f"Lot #{int(batch_id)} introuvable.")

            for method_name in ("export_movements_csv", "export_warehouse_movements_csv"):
                if hasattr(service, method_name):
                    fn = getattr(service, method_name)
                    sig = inspect.signature(fn)
                    kwargs: dict[str, object] = {}
                    if "warehouse_id" in sig.parameters and warehouse_id is not None:
                        kwargs["warehouse_id"] = int(warehouse_id)
                    if "batch_id" in sig.parameters and batch_id is not None:
                        kwargs["batch_id"] = int(batch_id)
                    rendered = str(fn(**kwargs))
                    if output is not None:
                        output.parent.mkdir(parents=True, exist_ok=True)
                        output.write_text(rendered, encoding="utf-8")
                    typer.echo(rendered)
                    return

            movements: list[object] = []
            if batch_id is not None and hasattr(service, "get_batch_movement_history"):
                movements = list(service.get_batch_movement_history(int(batch_id)))
            elif hasattr(service, "movement_repo") and hasattr(service.movement_repo, "list_all"):
                movements = list(service.movement_repo.list_all())

            if batch_id is not None:
                movements = [m for m in movements if getattr(m, "batch_id", None) == int(batch_id)]

            if warehouse_id is not None and hasattr(service, "batch_repo") and hasattr(service, "zone_repo"):
                zones = service.zone_repo.list_all() if hasattr(service.zone_repo, "list_all") else []
                wh_zone_ids = {
                    int(z.id) for z in zones
                    if getattr(z, "id", None) is not None and getattr(z, "warehouse_id", None) == int(warehouse_id)
                }
                batches = service.batch_repo.list_all() if hasattr(service.batch_repo, "list_all") else []
                allowed_batch_ids = {
                    int(b.id) for b in batches
                    if getattr(b, "id", None) is not None and getattr(b, "zone_id", None) in wh_zone_ids
                }
                movements = [
                    m for m in movements
                    if getattr(m, "batch_id", None) is not None and int(getattr(m, "batch_id")) in allowed_batch_ids
                ]

            buf = io.StringIO()
            fieldnames = ["id", "batch_id", "movement_type", "quantity", "created_at", "reason"]
            writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            for m in movements:
                reason_val = getattr(m, "reason", None)
                if reason_val is None:
                    reason_val = getattr(m, "note", "")
                created_val = getattr(m, "created_at", None) or getattr(m, "timestamp", "")
                writer.writerow(
                    {
                        "id": getattr(m, "id", ""),
                        "batch_id": getattr(m, "batch_id", ""),
                        "movement_type": getattr(m, "movement_type", getattr(m, "type", "")),
                        "quantity": getattr(m, "quantity", ""),
                        "created_at": created_val,
                        "reason": reason_val or "",
                    }
                )

            rendered = buf.getvalue()
            if output is not None:
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(rendered, encoding="utf-8")
            typer.echo(rendered)
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
    def export_movements_csv_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int | None = typer.Option(None, "--warehouse-id", help="Filtrer par identifiant d'entrep?t"),
        batch_id: int | None = typer.Option(None, "--batch-id", help="Filtrer par identifiant de lot"),
        output: Path | None = typer.Option(None, "--output", help="Fichier CSV de sortie optionnel"),
    ) -> None:
        """Exporte les mouvements de stock au format CSV."""
        import csv
        import io

        try:
            service = build_service(db_path)

            if warehouse_id is not None:
                service.warehouse_repo.get_by_id(int(warehouse_id))
                if hasattr(service, "warehouse_repo") and hasattr(service.warehouse_repo, "get_by_id"):
                    wh = service.warehouse_repo.get_by_id(int(warehouse_id))
                    if wh is None:
                        raise ValueError(f"Entrep?t #{int(warehouse_id)} introuvable.")

            if batch_id is not None and hasattr(service, "batch_repo") and hasattr(service.batch_repo, "get_by_id"):
                b = service.batch_repo.get_by_id(int(batch_id))
                if b is None:
                    raise ValueError(f"Lot #{int(batch_id)} introuvable.")

            # Utiliser une m?thode CSV d?di?e si pr?sente sur StockService
            for method_name in ("export_movements_csv", "export_warehouse_movements_csv"):
                if hasattr(service, method_name):
                    fn = getattr(service, method_name)
                    sig = inspect.signature(fn)
                    kwargs: dict[str, object] = {}
                    if "warehouse_id" in sig.parameters and warehouse_id is not None:
                        kwargs["warehouse_id"] = int(warehouse_id)
                    if "batch_id" in sig.parameters and batch_id is not None:
                        kwargs["batch_id"] = int(batch_id)
                    rendered = str(fn(**kwargs))
                    if output is not None:
                        output.parent.mkdir(parents=True, exist_ok=True)
                        output.write_text(rendered, encoding="utf-8")
                    typer.echo(rendered)
                    return

            # Sinon r?cup?rer les mouvements via le service ou movement_repo
            movements: list[object] = []
            if batch_id is not None and hasattr(service, "get_batch_movement_history"):
                movements = list(service.get_batch_movement_history(int(batch_id)))
            elif hasattr(service, "movement_repo") and hasattr(service.movement_repo, "list_all"):
                movements = list(service.movement_repo.list_all())

            if batch_id is not None:
                movements = [m for m in movements if getattr(m, "batch_id", None) == int(batch_id)]

            if warehouse_id is not None and hasattr(service, "batch_repo") and hasattr(service, "zone_repo"):
                allowed_batch_ids: set[int] = set()
                zones = service.zone_repo.list_all() if hasattr(service.zone_repo, "list_all") else []
                wh_zone_ids = {
                    int(z.id) for z in zones
                    if getattr(z, "id", None) is not None and getattr(z, "warehouse_id", None) == int(warehouse_id)
                }
                batches = service.batch_repo.list_all() if hasattr(service.batch_repo, "list_all") else []
                for b in batches:
                    if getattr(b, "id", None) is not None and getattr(b, "zone_id", None) in wh_zone_ids:
                        allowed_batch_ids.add(int(b.id))
                movements = [
                    m for m in movements
                    if getattr(m, "batch_id", None) is not None and int(getattr(m, "batch_id")) in allowed_batch_ids
                ]

            buf = io.StringIO()
            fieldnames = ["id", "batch_id", "movement_type", "quantity", "created_at", "reason"]
            writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            for m in movements:
                reason_val = getattr(m, "reason", None)
                if reason_val is None:
                    reason_val = getattr(m, "note", "")
                created_val = getattr(m, "created_at", None) or getattr(m, "timestamp", "")
                writer.writerow(
                    {
                        "id": getattr(m, "id", ""),
                        "batch_id": getattr(m, "batch_id", ""),
                        "movement_type": getattr(m, "movement_type", getattr(m, "type", "")),
                        "quantity": getattr(m, "quantity", ""),
                        "created_at": created_val,
                        "reason": reason_val or "",
                    }
                )

            rendered = buf.getvalue()
            if output is not None:
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(rendered, encoding="utf-8")
            typer.echo(rendered)
        except Exception as exc:
            typer.echo(f"Erreur : {{exc}}", err=True)
            raise typer.Exit(code=1) from exc


    @app.command("warehouse-report")
    def warehouse_report_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int = typer.Option(..., "--warehouse-id", help="Identifiant de l'entrep?t"),
        within_days: int = typer.Option(7, "--within-days", help="Fen?tre d'expiration en jours"),
        as_json: bool = typer.Option(False, "--json", help="Formater le rapport en JSON"),
        output: Path | None = typer.Option(None, "--output", help="Fichier de sortie optionnel"),
    ) -> None:
        """Affiche ou exporte le rapport d'inventaire d'un entrep?t."""
        import inspect
        import json

        try:
            service = build_service(db_path)

            if hasattr(service, "warehouse_repo") and hasattr(service.warehouse_repo, "get_by_id"):
                wh = service.warehouse_repo.get_by_id(int(warehouse_id))
                if wh is None:
                    raise ValueError(f"Entrep?t #{int(warehouse_id)} introuvable.")

            rendered: str | None = None

            if not as_json:
                for fmt_name in ("format_warehouse_report", "render_warehouse_report", "build_warehouse_report"):
                    if hasattr(service, fmt_name):
                        fn = getattr(service, fmt_name)
                        sig = inspect.signature(fn)
                        kwargs: dict[str, object] = {}
                        if "warehouse_id" in sig.parameters:
                            kwargs["warehouse_id"] = int(warehouse_id)
                        if "within_days" in sig.parameters:
                            kwargs["within_days"] = int(within_days)
                        out = fn(int(warehouse_id), **kwargs) if "warehouse_id" not in sig.parameters else fn(**kwargs)
                        rendered = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False, indent=2, default=str)
                        break

            if rendered is None:
                for sum_name in (
                    "export_warehouse_summary_json",
                    "get_warehouse_inventory_summary",
                    "get_warehouse_summary",
                ):
                    if hasattr(service, sum_name):
                        fn = getattr(service, sum_name)
                        sig = inspect.signature(fn)
                        kwargs = {}
                        if "warehouse_id" in sig.parameters:
                            kwargs["warehouse_id"] = int(warehouse_id)
                        if "within_days" in sig.parameters:
                            kwargs["within_days"] = int(within_days)
                        raw = fn(int(warehouse_id), **kwargs) if "warehouse_id" not in sig.parameters else fn(**kwargs)
                        if isinstance(raw, str):
                            rendered = raw
                        elif as_json:
                            rendered = json.dumps(raw, ensure_ascii=False, indent=2, default=str)
                        elif isinstance(raw, dict):
                            lines_out = [f"Rapport entrep?t #{int(warehouse_id)}"]
                            for k, v in raw.items():
                                lines_out.append(f"- {k} : {v}")
                            rendered = "\n".join(lines_out)
                        else:
                            rendered = str(raw)
                        break

            if rendered is None:
                raise AttributeError("Aucune m?thode de rapport ou synth?se d'entrep?t disponible sur le service.")

            if output is not None:
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(rendered, encoding="utf-8")

            typer.echo(rendered)
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc


    @app.command("fefo-fifo")
    def fefo_fifo_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        product_id: int = typer.Option(..., "--product-id", help="Identifiant du produit"),
        quantity: float = typer.Option(..., "--quantity", help="Quantit? ? planifier ou consommer"),
        strategy: str = typer.Option("FEFO", "--strategy", help="Strat?gie de sortie : FEFO ou FIFO"),
        consume: bool = typer.Option(False, "--consume/--plan-only", help="Consommer le stock ou planifier uniquement"),
        reason: str = typer.Option("Sortie FEFO/FIFO CLI", "--reason", help="Motif de consommation"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Planifie ou consomme le stock d'un produit selon la strat?gie FEFO ou FIFO."""
        import inspect
        import json

        try:
            pid = int(product_id)
            qty = float(quantity)
            strat = str(strategy).strip().upper()

            if strat not in {"FEFO", "FIFO"}:
                raise ValueError(f"Strat?gie non support?e : {strategy} (attendu FEFO ou FIFO).")
            if qty <= 0.0:
                raise ValueError("La quantit? doit ?tre strictement positive.")

            service = build_service(db_path)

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

            ranked = sorted(public_methods, key=lambda n: _rank(n, bool(consume)))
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

            if as_json:
                typer.echo(
                    json.dumps(
                        {
                            "product_id": pid,
                            "quantity": qty,
                            "strategy": strat,
                            "consumed": bool(consume),
                            "method": chosen_name,
                            "result": raw_res,
                        },
                        ensure_ascii=False,
                        indent=2,
                        default=str,
                    )
                )
            else:
                mode_label = "CONSOMMATION" if consume else "PLANIFICATION"
                typer.echo(f"[{strat} / {mode_label}] Produit #{pid} ? Quantit? : {qty:g}")
                typer.echo(json.dumps(raw_res, ensure_ascii=False, indent=2, default=str))
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc


    @app.command("audit-warehouse")
    @app.command("audit-warehouse-compliance")
    def audit_warehouse_compliance_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int = typer.Option(..., "--warehouse-id", help="Identifiant de l'entrep?t"),
        threshold: float = typer.Option(0.9, "--threshold", help="Seuil de saturation des zones (0.0 ? 1.0)"),
        within_days: int = typer.Option(7, "--within-days", help="Fen?tre d'expiration en jours"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
        output: Path | None = typer.Option(None, "--output", help="Fichier de sortie optionnel"),
    ) -> None:
        """Ex?cute l'audit de conformit? d'un entrep?t via audit_warehouse_compliance."""
        import inspect
        import json

        try:
            wid = int(warehouse_id)
            thresh = float(threshold)
            days = int(within_days)

            service = build_service(db_path)

            if hasattr(service, "warehouse_repo") and hasattr(service.warehouse_repo, "get_by_id"):
                wh = service.warehouse_repo.get_by_id(wid)
                if wh is None:
                    raise ValueError(f"Entrep?t #{wid} introuvable.")

            fn = getattr(service, "audit_warehouse_compliance")
            sig = inspect.signature(fn)
            kwargs: dict[str, object] = {}

            for param_name, param in sig.parameters.items():
                if param_name == "self":
                    continue
                low = param_name.lower()
                if "warehouse" in low:
                    kwargs[param_name] = wid
                elif "threshold" in low or "util" in low or "satur" in low:
                    kwargs[param_name] = thresh
                elif "within" in low or "days" in low or "expir" in low:
                    kwargs[param_name] = days
                elif param.default is inspect.Parameter.empty:
                    kwargs[param_name] = wid

            raw_res = fn(**kwargs)
            audit_data = dict(raw_res) if isinstance(raw_res, dict) else {"result": raw_res}

            if as_json:
                rendered = json.dumps(audit_data, ensure_ascii=False, indent=2, default=str)
            else:
                lines_out = [
                    f"Audit de conformit? ? Entrep?t #{wid} (seuil={thresh:g}, fen?tre={days}j)",
                ]
                for k, v in audit_data.items():
                    lines_out.append(f"- {k} : {v}")
                rendered = "\n".join(lines_out)

            if output is not None:
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(rendered, encoding="utf-8")

            typer.echo(rendered)
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc


    @app.command("reconcile-batch")
    def reconcile_batch_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        batch_id: int = typer.Option(..., "--batch-id", help="Identifiant du lot"),
        counted_quantity: float = typer.Option(..., "--counted-quantity", "--quantity", help="Quantit? physique constat?e"),
        reason: str = typer.Option("R?conciliation inventaire CLI", "--reason", help="Motif de r?conciliation"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """R?concilie la quantit? d'un lot avec l'inventaire physique via reconcile_batch_count."""
        import inspect
        import json

        try:
            bid = int(batch_id)
            qty = float(counted_quantity)

            service = build_service(db_path)

            if hasattr(service, "batch_repo") and hasattr(service.batch_repo, "get_by_id"):
                batch = service.batch_repo.get_by_id(bid)
                if batch is None:
                    raise ValueError(f"Lot #{bid} introuvable.")

            fn = getattr(service, "reconcile_batch_count")
            sig = inspect.signature(fn)
            kwargs: dict[str, object] = {}

            for param_name, param in sig.parameters.items():
                if param_name == "self":
                    continue
                low = param_name.lower()
                if "batch" in low:
                    kwargs[param_name] = bid
                elif "count" in low or "qty" in low or "quantity" in low or "actual" in low:
                    kwargs[param_name] = qty
                elif "reason" in low or "note" in low:
                    kwargs[param_name] = reason
                elif param.default is inspect.Parameter.empty:
                    kwargs[param_name] = qty

            raw_res = fn(**kwargs)
            updated_batch = (
                service.batch_repo.get_by_id(bid)
                if hasattr(service, "batch_repo") and hasattr(service.batch_repo, "get_by_id")
                else None
            )
            new_qty = getattr(updated_batch, "quantity", None)

            if as_json:
                typer.echo(
                    json.dumps(
                        {
                            "batch_id": bid,
                            "counted_quantity": qty,
                            "new_quantity": new_qty,
                            "reason": reason,
                            "result": raw_res,
                        },
                        ensure_ascii=False,
                        indent=2,
                        default=str,
                    )
                )
            else:
                typer.echo(
                    f"Lot #{bid} r?concili? : nouvelle quantit? = {new_qty if new_qty is not None else qty} (r?sultat : {raw_res})."
                )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc

    @app.command("release-batch-reservations")
    def release_batch_reservations_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        batch_id: int = typer.Option(..., "--batch-id", help="Identifiant du lot"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Lib?re toutes les r?servations d'un lot via release_all_reservations_for_batch."""
        import inspect
        import json

        try:
            bid = int(batch_id)
            service = build_service(db_path)

            batch_repo = getattr(service, "batch_repo", None)
            if batch_repo is not None and hasattr(batch_repo, "get_by_id"):
                if batch_repo.get_by_id(bid) is None:
                    raise ValueError(f"Lot #{bid} introuvable.")

            fn = getattr(service, "release_all_reservations_for_batch")
            sig = inspect.signature(fn)
            kwargs: dict[str, object] = {}
            for pname, param in sig.parameters.items():
                if pname == "self":
                    continue
                low = pname.lower()
                if "batch" in low:
                    kwargs[pname] = bid
                elif param.default is inspect.Parameter.empty:
                    kwargs[pname] = bid

            result = fn(**kwargs)
            updated = (
                batch_repo.get_by_id(bid)
                if batch_repo is not None and hasattr(batch_repo, "get_by_id")
                else None
            )
            reserved_after = getattr(updated, "reserved_quantity", None)

            if as_json:
                typer.echo(
                    json.dumps(
                        {
                            "batch_id": bid,
                            "reserved_quantity": reserved_after,
                            "result": result,
                        },
                        ensure_ascii=False,
                        indent=2,
                        default=str,
                    )
                )
            else:
                typer.echo(
                    f"R?servations du lot #{bid} lib?r?es (r?serv? restant : {reserved_after}, r?sultat : {result})."
                )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc

    @app.command("product-stock")
    def product_stock_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        product_id: int = typer.Option(..., "--product-id", help="Identifiant du produit"),
        warehouse_id: int | None = typer.Option(None, "--warehouse-id", help="Filtrer par identifiant d'entrep?t"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Calcule le stock total d'un produit."""
        import inspect
        import json

        try:
            pid = int(product_id)
            wid = int(warehouse_id) if warehouse_id is not None else None
            service = build_service(db_path)

            prod_repo = getattr(service, "product_repo", None)
            prod_obj = (
                prod_repo.get_by_id(pid)
                if prod_repo is not None and hasattr(prod_repo, "get_by_id")
                else None
            )
            if prod_repo is not None and hasattr(prod_repo, "get_by_id") and prod_obj is None:
                raise ValueError(f"Produit #{pid} introuvable.")

            total_qty: float | None = None
            reserved_qty: float = 0.0
            available_qty: float | None = None

            if wid is None:
                for mname in (
                    "get_total_stock_for_product",
                    "get_product_total_stock",
                    "get_total_product_stock",
                    "get_product_stock",
                ):
                    if hasattr(service, mname) and callable(getattr(service, mname)):
                        fn = getattr(service, mname)
                        sig = inspect.signature(fn)
                        kwargs: dict[str, object] = {}
                        for pname, param in sig.parameters.items():
                            if pname == "self":
                                continue
                            low = pname.lower()
                            if "product" in low:
                                kwargs[pname] = pid
                            elif param.default is inspect.Parameter.empty:
                                kwargs[pname] = pid
                        raw_val = fn(**kwargs)
                        if isinstance(raw_val, (int, float)):
                            total_qty = float(raw_val)
                        elif isinstance(raw_val, dict):
                            for k in ("total_quantity", "total_stock", "quantity", "total"):
                                if k in raw_val and raw_val[k] is not None:
                                    total_qty = float(raw_val[k])
                                    break
                            for rk in ("reserved_quantity", "reserved"):
                                if rk in raw_val and raw_val[rk] is not None:
                                    reserved_qty = float(raw_val[rk])
                                    break
                            for ak in ("available_quantity", "available"):
                                if ak in raw_val and raw_val[ak] is not None:
                                    available_qty = float(raw_val[ak])
                                    break
                        break

            if total_qty is None:
                batch_repo = getattr(service, "batch_repo", None)
                zone_repo = getattr(service, "zone_repo", None)
                allowed_zone_ids: set[int] | None = None
                if wid is not None and zone_repo is not None:
                    if hasattr(zone_repo, "list_by_warehouse"):
                        allowed_zone_ids = {
                            int(getattr(z, "id"))
                            for z in zone_repo.list_by_warehouse(wid)
                            if getattr(z, "id", None) is not None
                        }
                    elif hasattr(zone_repo, "list_all"):
                        allowed_zone_ids = {
                            int(getattr(z, "id"))
                            for z in zone_repo.list_all()
                            if getattr(z, "warehouse_id", None) == wid and getattr(z, "id", None) is not None
                        }

                batches: list[object] = []
                if batch_repo is not None:
                    if hasattr(batch_repo, "list_by_product"):
                        batches = list(batch_repo.list_by_product(pid))
                    elif hasattr(batch_repo, "list_all"):
                        batches = [
                            b for b in batch_repo.list_all()
                            if getattr(b, "product_id", None) == pid
                        ]

                if allowed_zone_ids is not None:
                    batches = [
                        b for b in batches
                        if getattr(b, "zone_id", None) in allowed_zone_ids
                    ]

                total_qty = sum(float(getattr(b, "quantity", 0.0) or 0.0) for b in batches)
                reserved_qty = sum(float(getattr(b, "reserved_quantity", 0.0) or 0.0) for b in batches)

            if available_qty is None:
                available_qty = float(total_qty) - float(reserved_qty)

            payload = {
                "product_id": pid,
                "sku": getattr(prod_obj, "sku", None),
                "name": getattr(prod_obj, "name", None),
                "warehouse_id": wid,
                "total_quantity": float(total_qty),
                "reserved_quantity": float(reserved_qty),
                "available_quantity": float(available_qty),
            }

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                typer.echo(
                    f"Produit #{pid} ? Stock total : {payload['total_quantity']} "
                    f"(r?serv? : {payload['reserved_quantity']}, disponible : {payload['available_quantity']})."
                )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc

    @app.command("expiring-batches")
    def expiring_batches_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        within_days: int = typer.Option(7, "--within-days", help="Fen?tre d'expiration en jours (inclut les lots expir?s)"),
        warehouse_id: int | None = typer.Option(None, "--warehouse-id", help="Filtrer par identifiant d'entrep?t"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Liste les lots expir?s ou proches de l'expiration."""
        import json
        from datetime import datetime, timedelta, timezone

        def _parse_dt(val: object) -> datetime | None:
            if val is None:
                return None
            if isinstance(val, datetime):
                dt = val
            elif isinstance(val, str):
                try:
                    dt = datetime.fromisoformat(val)
                except ValueError:
                    return None
            else:
                return None
            if dt.tzinfo is None:
                return dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)

        try:
            days = int(within_days)
            if days < 0:
                raise ValueError("La fen?tre --within-days doit ?tre sup?rieure ou ?gale ? 0.")
            wid = int(warehouse_id) if warehouse_id is not None else None
            service = build_service(db_path)

            batch_repo = getattr(service, "batch_repo", None)
            zone_repo = getattr(service, "zone_repo", None)

            all_batches: list[object] = []
            if batch_repo is not None:
                if hasattr(batch_repo, "list_all"):
                    all_batches = list(batch_repo.list_all())
                elif hasattr(batch_repo, "get_all"):
                    all_batches = list(batch_repo.get_all())

            zone_to_wh: dict[int, int | None] = {}
            if zone_repo is not None and hasattr(zone_repo, "list_all"):
                for z in zone_repo.list_all():
                    zid = getattr(z, "id", None)
                    if zid is not None:
                        zone_to_wh[int(zid)] = getattr(z, "warehouse_id", None)

            now_utc = datetime.now(timezone.utc)
            cutoff = now_utc + timedelta(days=days)
            matched: list[dict[str, object]] = []

            for b in all_batches:
                b_zid = getattr(b, "zone_id", None)
                b_wid = zone_to_wh.get(int(b_zid)) if b_zid is not None else None
                if wid is not None and b_wid != wid:
                    continue

                exp_dt = _parse_dt(getattr(b, "expires_at", None))
                if exp_dt is None:
                    continue

                if exp_dt <= cutoff:
                    status = "expired" if exp_dt <= now_utc else "expiring_soon"
                    days_left = (exp_dt - now_utc).total_seconds() / 86400.0
                    matched.append({
                        "batch_id": getattr(b, "id", None),
                        "batch_code": getattr(b, "batch_code", None),
                        "product_id": getattr(b, "product_id", None),
                        "zone_id": b_zid,
                        "warehouse_id": b_wid,
                        "quantity": float(getattr(b, "quantity", 0.0) or 0.0),
                        "reserved_quantity": float(getattr(b, "reserved_quantity", 0.0) or 0.0),
                        "expires_at": exp_dt.isoformat(),
                        "days_remaining": round(days_left, 2),
                        "status": status,
                    })

            matched.sort(key=lambda item: str(item["expires_at"]))

            payload = {
                "within_days": days,
                "warehouse_id": wid,
                "count": len(matched),
                "batches": matched,
            }

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                typer.echo(f"Lots expir?s ou expirant sous {days} j : {len(matched)}")
                for row in matched:
                    typer.echo(
                        f"  - [{row['status']}] {row['batch_code']} (id={row['batch_id']}, "
                        f"qt?={row['quantity']}, expire={row['expires_at']}, jours={row['days_remaining']})"
                    )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc

    @app.command("zone-stock")
    def zone_stock_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        zone_id: int = typer.Option(..., "--zone-id", help="Identifiant de la zone de stockage"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Calcule le stock total d'une zone de stockage."""
        import json

        try:
            zid = int(zone_id)
            service = build_service(db_path)

            zone_repo = getattr(service, "zone_repo", None)
            batch_repo = getattr(service, "batch_repo", None)

            zone_obj = (
                zone_repo.get_by_id(zid)
                if zone_repo is not None and hasattr(zone_repo, "get_by_id")
                else None
            )
            if zone_repo is not None and hasattr(zone_repo, "get_by_id") and zone_obj is None:
                raise ValueError(f"Zone #{zid} introuvable.")

            batches: list[object] = []
            if batch_repo is not None:
                if hasattr(batch_repo, "list_by_zone"):
                    batches = list(batch_repo.list_by_zone(zid))
                elif hasattr(batch_repo, "list_all"):
                    batches = [
                        b for b in batch_repo.list_all()
                        if getattr(b, "zone_id", None) == zid
                    ]

            total_qty = sum(float(getattr(b, "quantity", 0.0) or 0.0) for b in batches)
            reserved_qty = sum(float(getattr(b, "reserved_quantity", 0.0) or 0.0) for b in batches)
            available_qty = float(total_qty) - float(reserved_qty)

            cap_val = getattr(zone_obj, "max_capacity_kg", None)
            max_cap = float(cap_val) if cap_val is not None else None
            remaining_cap = (float(max_cap) - float(total_qty)) if max_cap is not None else None

            payload = {
                "zone_id": zid,
                "code": getattr(zone_obj, "code", None),
                "warehouse_id": getattr(zone_obj, "warehouse_id", None),
                "batch_count": len(batches),
                "total_quantity": float(total_qty),
                "reserved_quantity": float(reserved_qty),
                "available_quantity": float(available_qty),
                "max_capacity_kg": max_cap,
                "remaining_capacity_kg": remaining_cap,
            }

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                typer.echo(
                    f"Zone #{zid} ({payload['code'] or 'N/A'}) ? Stock total : {payload['total_quantity']} "
                    f"(r?serv? : {payload['reserved_quantity']}, disponible : {payload['available_quantity']}, "
                    f"lots : {payload['batch_count']})."
                )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc

    @app.command("transfer-batch")
    def transfer_batch_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        batch_id: int = typer.Option(..., "--batch-id", help="Identifiant du lot source"),
        target_zone_id: int = typer.Option(..., "--target-zone-id", help="Identifiant de la zone cible"),
        quantity: float | None = typer.Option(None, "--quantity", help="Quantit? ? transf?rer (par d?faut : lot complet)"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Transf?re un lot ou une quantit? entre deux zones de stockage."""
        import copy
        import inspect
        import json
        from datetime import datetime, timezone

        try:
            bid = int(batch_id)
            tzid = int(target_zone_id)
            service = build_service(db_path)

            batch_repo = getattr(service, "batch_repo", None)
            zone_repo = getattr(service, "zone_repo", None)
            movement_repo = (
                getattr(service, "movement_repo", None)
                or getattr(service, "stock_movement_repo", None)
                or getattr(service, "movements_repo", None)
            )

            if batch_repo is None or not hasattr(batch_repo, "get_by_id"):
                raise RuntimeError("D?p?t de lots indisponible sur le service.")
            src_batch = batch_repo.get_by_id(bid)
            if src_batch is None:
                raise ValueError(f"Lot source #{bid} introuvable.")

            src_zid = getattr(src_batch, "zone_id", None)
            if src_zid is not None and int(src_zid) == tzid:
                raise ValueError(f"La zone cible #{tzid} est identique ? la zone source du lot #{bid}.")

            if zone_repo is not None and hasattr(zone_repo, "get_by_id"):
                if zone_repo.get_by_id(tzid) is None:
                    raise ValueError(f"Zone cible #{tzid} introuvable.")

            src_qty = float(getattr(src_batch, "quantity", 0.0) or 0.0)
            src_res = float(getattr(src_batch, "reserved_quantity", 0.0) or 0.0)
            src_avail = max(0.0, src_qty - src_res)

            if quantity is not None:
                xfer_qty = float(quantity)
                if xfer_qty <= 0.0:
                    raise ValueError("La quantit? ? transf?rer doit ?tre strictement positive.")
                if xfer_qty > src_avail + 1e-9:
                    raise ValueError(
                        f"Quantit? demand?e ({xfer_qty}) sup?rieure au stock disponible ({src_avail}) sur le lot #{bid}."
                    )
            else:
                xfer_qty = src_qty
                if xfer_qty <= 0.0:
                    raise ValueError(f"Le lot #{bid} a une quantit? nulle.")

            used_service_fn = False
            svc_result: object = None
            for mname in (
                "transfer_batch",
                "transfer_stock_between_zones",
                "move_batch_to_zone",
                "transfer_quantity",
            ):
                if hasattr(service, mname) and callable(getattr(service, mname)):
                    fn = getattr(service, mname)
                    sig = inspect.signature(fn)
                    kwargs: dict[str, object] = {}
                    for pname, param in sig.parameters.items():
                        if pname == "self":
                            continue
                        low = pname.lower()
                        if "batch" in low:
                            kwargs[pname] = bid
                        elif "target" in low or "dest" in low or "to_zone" in low or "zone" in low:
                            kwargs[pname] = tzid
                        elif "qty" in low or "quantity" in low or "amount" in low:
                            kwargs[pname] = xfer_qty
                        elif param.default is inspect.Parameter.empty:
                            break
                    else:
                        svc_result = fn(**kwargs)
                        used_service_fn = True
                        break

            created_batch_id: int | None = None
            if not used_service_fn:
                is_full_transfer = abs(xfer_qty - src_qty) <= 1e-9 and src_res <= 1e-9
                if is_full_transfer:
                    src_batch.zone_id = tzid
                    batch_repo.save(src_batch)
                else:
                    src_batch.quantity = round(src_qty - xfer_qty, 6)
                    batch_repo.save(src_batch)

                    dst_batch = copy.copy(src_batch)
                    dst_batch.id = None
                    dst_batch.zone_id = tzid
                    dst_batch.quantity = round(xfer_qty, 6)
                    dst_batch.reserved_quantity = 0.0
                    base_code = str(getattr(src_batch, "batch_code", f"LOT-{bid}"))
                    suffix = datetime.now(timezone.utc).strftime("%H%M%S%f")
                    dst_batch.batch_code = f"{base_code}-Z{tzid}-{suffix}"
                    saved_dst = batch_repo.save(dst_batch)
                    created_batch_id = getattr(saved_dst, "id", None)

                if movement_repo is not None and hasattr(movement_repo, "save"):
                    try:
                        from n_logi_pro.domain.models import StockMovement
                        movement_repo.save(
                            StockMovement(
                                id=None,
                                batch_id=bid,
                                product_id=getattr(src_batch, "product_id", None),
                                movement_type="transfer_out",
                                quantity=xfer_qty,
                                reason=f"Transfert zone #{src_zid} -> zone #{tzid}",
                            )
                        )
                        movement_repo.save(
                            StockMovement(
                                id=None,
                                batch_id=created_batch_id if created_batch_id is not None else bid,
                                product_id=getattr(src_batch, "product_id", None),
                                movement_type="transfer_in",
                                quantity=xfer_qty,
                                reason=f"R?ception transfert depuis zone #{src_zid}",
                            )
                        )
                    except Exception:
                        pass

            reloaded_src = batch_repo.get_by_id(bid)
            payload = {
                "batch_id": bid,
                "source_zone_id": src_zid,
                "target_zone_id": tzid,
                "transferred_quantity": float(xfer_qty),
                "source_batch_remaining_quantity": float(getattr(reloaded_src, "quantity", 0.0) or 0.0),
                "created_target_batch_id": created_batch_id,
                "service_result": svc_result if isinstance(svc_result, (str, int, float, bool, dict, list, type(None))) else str(svc_result),
            }

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                typer.echo(
                    f"Transfert effectu? : {payload['transferred_quantity']} sur lot #{bid} "
                    f"(zone #{src_zid} -> zone #{tzid}, lot cible : {created_batch_id or bid})."
                )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc

    @app.command("adjust-batch-quantity")
    def adjust_batch_quantity_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        batch_id: int | None = typer.Option(None, "--batch-id", help="Identifiant du lot"),
        batch_code: str | None = typer.Option(None, "--batch-code", help="Code du lot"),
        delta: float | None = typer.Option(None, "--delta", help="Variation de quantit? (peut ?tre n?gative)"),
        new_quantity: float | None = typer.Option(None, "--new-quantity", help="Nouvelle quantit? absolue (>= 0)"),
        reason: str = typer.Option("manual-adjustment", "--reason", help="Motif de l'ajustement pour la tra?abilit?"),
        dry_run: bool = typer.Option(False, "--dry-run", help="Simuler l'ajustement sans modifier la base"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Ajuste la quantit? d'un lot et enregistre un mouvement de tra?abilit?."""
        import inspect
        import json
        from datetime import datetime, timezone
        from sqlalchemy import select
        from n_logi_pro.infrastructure import repositories_sqlite as repo_mod

        db_mgr = None
        try:
            if batch_id is None and (batch_code is None or not batch_code.strip()):
                raise ValueError("Sp?cifiez --batch-id ou --batch-code.")
            if delta is None and new_quantity is None:
                raise ValueError("Sp?cifiez --delta ou --new-quantity.")
            if delta is not None and new_quantity is not None:
                raise ValueError("Sp?cifiez uniquement --delta ou --new-quantity, pas les deux.")

            clean_reason = reason.strip() if reason and reason.strip() else "manual-adjustment"
            db_mgr = repo_mod.DatabaseManager(str(db_path))
            engine = db_mgr.get_engine()
            repo_mod.Base.metadata.create_all(bind=engine)
            session_maker = db_mgr.get_session_maker()

            mv_orm = getattr(repo_mod, "StockMovementORM", None)
            if mv_orm is None:
                for attr_name in dir(repo_mod):
                    if "MovementORM" in attr_name:
                        mv_orm = getattr(repo_mod, attr_name)
                        break

            with session_maker() as session:
                all_batches = list(session.scalars(select(repo_mod.StockBatchORM)).all())
                target_batch = None
                for b in all_batches:
                    if batch_id is not None and getattr(b, "id", None) is not None and int(getattr(b, "id")) == int(batch_id):
                        target_batch = b
                        break
                    if (
                        batch_code is not None
                        and batch_code.strip()
                        and str(getattr(b, "batch_code", "") or "").strip().lower() == batch_code.strip().lower()
                    ):
                        target_batch = b
                        break

                if target_batch is None:
                    raise ValueError("Lot introuvable pour l'identifiant ou le code sp?cifi?.")

                t_id = int(getattr(target_batch, "id")) if getattr(target_batch, "id", None) is not None else None
                t_code = getattr(target_batch, "batch_code", None)
                prev_qty = round(float(getattr(target_batch, "quantity", 0.0) or 0.0), 6)
                res_qty = round(float(getattr(target_batch, "reserved_quantity", 0.0) or 0.0), 6)

                if new_quantity is not None:
                    target_qty = round(float(new_quantity), 6)
                    adj_delta = round(target_qty - prev_qty, 6)
                else:
                    adj_delta = round(float(delta), 6)
                    target_qty = round(prev_qty + adj_delta, 6)

                if target_qty < -1e-9:
                    raise ValueError(f"La quantit? r?sultante ({target_qty}) ne peut pas ?tre n?gative.")
                if target_qty < 0.0:
                    target_qty = 0.0
                if target_qty + 1e-9 < res_qty:
                    raise ValueError(
                        f"La quantit? r?sultante ({target_qty}) est inf?rieure ? la quantit? r?serv?e ({res_qty})."
                    )

                b_zid = getattr(target_batch, "zone_id", None)
                if b_zid is not None and adj_delta > 1e-9:
                    z_orm = session.get(repo_mod.StorageZoneORM, int(b_zid))
                    if z_orm is not None:
                        z_dom = repo_mod._zone_to_domain(z_orm) if hasattr(repo_mod, "_zone_to_domain") else z_orm
                        max_cap = float(getattr(z_dom, "max_capacity_kg", 0.0) or 0.0)
                        if max_cap > 0.0:
                            zone_batches = list(
                                session.scalars(
                                    select(repo_mod.StockBatchORM).where(repo_mod.StockBatchORM.zone_id == int(b_zid))
                                ).all()
                            )
                            cur_zone_load = sum(float(getattr(zb, "quantity", 0.0) or 0.0) for zb in zone_batches)
                            if (cur_zone_load + adj_delta) > (max_cap + 1e-9):
                                raise ValueError(
                                    f"Capacit? de zone d?pass?e ({cur_zone_load + adj_delta:.2f} > {max_cap:.2f} kg)."
                                )

                movement_recorded = False
                now_utc = datetime.now(timezone.utc)
                if not dry_run:
                    target_batch.quantity = target_qty
                    if mv_orm is not None and abs(adj_delta) > 1e-9:
                        cols = getattr(getattr(mv_orm, "__table__", None), "columns", None)
                        col_names = set(cols.keys()) if cols is not None else set(inspect.signature(mv_orm).parameters.keys())
                        mv_kwargs: dict[str, object] = {}
                        if "batch_id" in col_names and t_id is not None:
                            mv_kwargs["batch_id"] = t_id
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
                            mv_kwargs["created_at"] = now_utc
                        elif "timestamp" in col_names:
                            mv_kwargs["timestamp"] = now_utc
                        session.add(mv_orm(**mv_kwargs))
                        movement_recorded = True
                    session.commit()

            payload = {
                "dry_run": bool(dry_run),
                "batch_id": t_id,
                "batch_code": t_code,
                "previous_quantity": prev_qty,
                "delta": adj_delta,
                "new_quantity": target_qty if not dry_run else prev_qty,
                "expected_quantity": target_qty,
                "reason": clean_reason,
                "movement_recorded": movement_recorded,
            }

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                mode_lbl = " (dry-run)" if dry_run else ""
                typer.echo(
                    f"Ajustement lot {t_code} (#{t_id}){mode_lbl} : "
                    f"{prev_qty} -> {target_qty} (delta={adj_delta:+g}, motif={clean_reason})."
                )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
        finally:
            if db_mgr is not None:
                try:
                    db_mgr.get_engine().dispose()
                except Exception:
                    pass

    @app.command("audit-warehouse-integrity")
    def audit_warehouse_integrity_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int = typer.Option(..., "--warehouse-id", help="Identifiant de l'entrep?t"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat d'audit au format JSON"),
    ) -> None:
        """Audite l'int?grit? des r?servations et des capacit?s d'un entrep?t."""
        import json

        try:
            wid = int(warehouse_id)
            service = build_service(db_path)

            wh_repo = getattr(service, "warehouse_repo", None)
            zone_repo = getattr(service, "zone_repo", None)
            batch_repo = getattr(service, "batch_repo", None)

            if wh_repo is not None and hasattr(wh_repo, "get_by_id"):
                if wh_repo.get_by_id(wid) is None:
                    raise ValueError(f"Entrep?t #{wid} introuvable.")

            zones: list[object] = []
            if zone_repo is not None:
                if hasattr(zone_repo, "list_by_warehouse"):
                    zones = list(zone_repo.list_by_warehouse(wid))
                elif hasattr(zone_repo, "list_all"):
                    zones = [
                        z for z in zone_repo.list_all()
                        if getattr(z, "warehouse_id", None) == wid
                    ]

            zone_ids = {
                int(getattr(z, "id"))
                for z in zones
                if getattr(z, "id", None) is not None
            }

            batches: list[object] = []
            if batch_repo is not None:
                for zid in sorted(zone_ids):
                    if hasattr(batch_repo, "list_by_zone"):
                        batches.extend(list(batch_repo.list_by_zone(zid)))
                if not batches and hasattr(batch_repo, "list_all"):
                    batches = [
                        b for b in batch_repo.list_all()
                        if getattr(b, "zone_id", None) in zone_ids
                    ]

            reservation_issues: list[dict[str, object]] = []
            load_by_zone: dict[int, float] = {zid: 0.0 for zid in zone_ids}

            for b in batches:
                bid_val = getattr(b, "id", None)
                bcode_val = getattr(b, "batch_code", None)
                zid_val = getattr(b, "zone_id", None)
                qty = float(getattr(b, "quantity", 0.0) or 0.0)
                res_qty = float(getattr(b, "reserved_quantity", 0.0) or 0.0)

                if zid_val is not None and int(zid_val) in load_by_zone:
                    load_by_zone[int(zid_val)] = round(load_by_zone[int(zid_val)] + qty, 6)

                if qty < -1e-9:
                    reservation_issues.append({
                        "type": "negative_quantity",
                        "batch_id": bid_val,
                        "batch_code": bcode_val,
                        "quantity": qty,
                        "reserved_quantity": res_qty,
                    })
                if res_qty < -1e-9:
                    reservation_issues.append({
                        "type": "negative_reserved_quantity",
                        "batch_id": bid_val,
                        "batch_code": bcode_val,
                        "quantity": qty,
                        "reserved_quantity": res_qty,
                    })
                elif res_qty > qty + 1e-9:
                    reservation_issues.append({
                        "type": "reserved_exceeds_quantity",
                        "batch_id": bid_val,
                        "batch_code": bcode_val,
                        "quantity": qty,
                        "reserved_quantity": res_qty,
                        "excess": round(res_qty - qty, 6),
                    })

            capacity_issues: list[dict[str, object]] = []
            zone_checks: list[dict[str, object]] = []
            for z in zones:
                zid_raw = getattr(z, "id", None)
                if zid_raw is None:
                    continue
                zid_int = int(zid_raw)
                zcode = getattr(z, "code", None)
                max_cap_raw = getattr(z, "max_capacity_kg", None)
                max_cap = float(max_cap_raw) if max_cap_raw is not None else None
                cur_load = float(load_by_zone.get(zid_int, 0.0))
                over_cap = (max_cap is not None) and (cur_load > max_cap + 1e-9)
                zone_checks.append({
                    "zone_id": zid_int,
                    "code": zcode,
                    "load_kg": cur_load,
                    "max_capacity_kg": max_cap,
                    "over_capacity": over_cap,
                })
                if over_cap and max_cap is not None:
                    capacity_issues.append({
                        "type": "zone_capacity_exceeded",
                        "zone_id": zid_int,
                        "code": zcode,
                        "load_kg": cur_load,
                        "max_capacity_kg": max_cap,
                        "excess_kg": round(cur_load - max_cap, 6),
                    })

            total_issues = len(reservation_issues) + len(capacity_issues)
            healthy = total_issues == 0

            report = {
                "warehouse_id": wid,
                "healthy": healthy,
                "zone_count": len(zones),
                "batch_count": len(batches),
                "reservation_issues_count": len(reservation_issues),
                "capacity_issues_count": len(capacity_issues),
                "total_issues": total_issues,
                "reservation_issues": reservation_issues,
                "capacity_issues": capacity_issues,
                "zones": zone_checks,
            }

            if as_json:
                typer.echo(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                typer.echo(
                    f"Audit entrep?t #{wid} ? Sain : {healthy} "
                    f"(anomalies r?servation : {len(reservation_issues)}, anomalies capacit? : {len(capacity_issues)})."
                )
                for issue in reservation_issues:
                    typer.echo(f"  - [R?servation] {issue}")
                for issue in capacity_issues:
                    typer.echo(f"  - [Capacit?] {issue}")

            if not healthy:
                raise typer.Exit(code=1)
        except typer.Exit:
            raise
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc

    @app.command("reconcile-warehouse")
    def reconcile_warehouse_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int = typer.Option(..., "--warehouse-id", help="Identifiant de l'entrep?t"),
        dry_run: bool = typer.Option(False, "--dry-run", help="Simuler la r?conciliation sans ?crire en base"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """R?concilie tous les lots d'un entrep?t."""
        import inspect
        import json

        try:
            wid = int(warehouse_id)
            service = build_service(db_path)

            wh_repo = getattr(service, "warehouse_repo", None)
            zone_repo = getattr(service, "zone_repo", None)
            batch_repo = getattr(service, "batch_repo", None)
            movement_repo = (
                getattr(service, "movement_repo", None)
                or getattr(service, "stock_movement_repo", None)
                or getattr(service, "movements_repo", None)
            )

            if wh_repo is not None and hasattr(wh_repo, "get_by_id"):
                if wh_repo.get_by_id(wid) is None:
                    raise ValueError(f"Entrep?t #{wid} introuvable.")

            zones: list[object] = []
            if zone_repo is not None:
                if hasattr(zone_repo, "list_by_warehouse"):
                    zones = list(zone_repo.list_by_warehouse(wid))
                elif hasattr(zone_repo, "list_all"):
                    zones = [
                        z for z in zone_repo.list_all()
                        if getattr(z, "warehouse_id", None) == wid
                    ]

            zone_ids = {
                int(getattr(z, "id"))
                for z in zones
                if getattr(z, "id", None) is not None
            }

            batches: list[object] = []
            if batch_repo is not None:
                for zid in sorted(zone_ids):
                    if hasattr(batch_repo, "list_by_zone"):
                        batches.extend(list(batch_repo.list_by_zone(zid)))
                if not batches and hasattr(batch_repo, "list_all"):
                    batches = [
                        b for b in batch_repo.list_all()
                        if getattr(b, "zone_id", None) in zone_ids
                    ]

            all_movements: list[object] = []
            if movement_repo is not None:
                if hasattr(movement_repo, "list_all"):
                    all_movements = list(movement_repo.list_all())
                elif hasattr(movement_repo, "get_all"):
                    all_movements = list(movement_repo.get_all())

            movements_by_batch: dict[int, list[object]] = {}
            for mv in all_movements:
                mv_bid = getattr(mv, "batch_id", None)
                if mv_bid is not None:
                    movements_by_batch.setdefault(int(mv_bid), []).append(mv)

            reconcile_batch_fn = getattr(service, "reconcile_batch", None)
            reconcile_batch_sig = (
                inspect.signature(reconcile_batch_fn)
                if callable(reconcile_batch_fn)
                else None
            )

            details: list[dict[str, object]] = []
            reconciled_count = 0

            for b in batches:
                bid_raw = getattr(b, "id", None)
                bid_int = int(bid_raw) if bid_raw is not None else None
                bcode = getattr(b, "batch_code", None)
                old_qty = float(getattr(b, "quantity", 0.0) or 0.0)
                old_res = float(getattr(b, "reserved_quantity", 0.0) or 0.0)

                new_qty = old_qty
                new_res = old_res
                used_service = False

                if not dry_run and callable(reconcile_batch_fn) and reconcile_batch_sig is not None and bid_int is not None:
                    kwargs: dict[str, object] = {}
                    supported = True
                    for pname, param in reconcile_batch_sig.parameters.items():
                        if pname == "self":
                            continue
                        low = pname.lower()
                        if "batch" in low:
                            kwargs[pname] = bid_int
                        elif param.default is inspect.Parameter.empty:
                            supported = False
                            break
                    if supported:
                        reconcile_batch_fn(**kwargs)
                        used_service = True
                        refreshed = batch_repo.get_by_id(bid_int) if batch_repo is not None and hasattr(batch_repo, "get_by_id") else None
                        if refreshed is not None:
                            new_qty = float(getattr(refreshed, "quantity", new_qty) or 0.0)
                            new_res = float(getattr(refreshed, "reserved_quantity", new_res) or 0.0)

                if not used_service:
                    if bid_int is not None and bid_int in movements_by_batch:
                        net_from_mv = 0.0
                        has_signed_mv = False
                        for mv in movements_by_batch[bid_int]:
                            mtype = str(getattr(mv, "movement_type", "") or "").lower()
                            mqty = float(getattr(mv, "quantity", 0.0) or 0.0)
                            if "out" in mtype or "exit" in mtype or "issue" in mtype or "consume" in mtype or "loss" in mtype:
                                net_from_mv -= abs(mqty)
                                has_signed_mv = True
                            elif "in" in mtype or "entry" in mtype or "receipt" in mtype or "add" in mtype:
                                net_from_mv += abs(mqty)
                                has_signed_mv = True
                        if has_signed_mv and net_from_mv >= 0.0 and abs(net_from_mv - old_qty) > 1e-9:
                            new_qty = round(net_from_mv, 6)

                    if new_qty < 0.0:
                        new_qty = 0.0
                    if new_res < 0.0:
                        new_res = 0.0
                    if new_res > new_qty:
                        new_res = new_qty

                    changed = (abs(new_qty - old_qty) > 1e-9) or (abs(new_res - old_res) > 1e-9)
                    if changed and not dry_run and batch_repo is not None and hasattr(batch_repo, "save"):
                        b.quantity = round(new_qty, 6)
                        b.reserved_quantity = round(new_res, 6)
                        batch_repo.save(b)

                changed_final = (abs(new_qty - old_qty) > 1e-9) or (abs(new_res - old_res) > 1e-9)
                if changed_final:
                    reconciled_count += 1

                details.append({
                    "batch_id": bid_int,
                    "batch_code": bcode,
                    "previous_quantity": old_qty,
                    "quantity": round(new_qty, 6),
                    "previous_reserved_quantity": old_res,
                    "reserved_quantity": round(new_res, 6),
                    "changed": changed_final,
                })

            payload = {
                "warehouse_id": wid,
                "dry_run": bool(dry_run),
                "total_batches": len(batches),
                "reconciled_batches_count": reconciled_count,
                "batches": details,
            }

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                mode_lbl = " (dry-run)" if dry_run else ""
                typer.echo(
                    f"R?conciliation entrep?t #{wid}{mode_lbl} : "
                    f"{reconciled_count}/{len(batches)} lot(s) ajust?(s)."
                )
                for row in details:
                    if row["changed"]:
                        typer.echo(
                            f"  - Lot {row['batch_code']} (#{row['batch_id']}) : "
                            f"qt? {row['previous_quantity']} -> {row['quantity']}, "
                            f"r?serv? {row['previous_reserved_quantity']} -> {row['reserved_quantity']}"
                        )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc



    @app.command("list-warehouses")
    def list_warehouses_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int | None = typer.Option(None, "--warehouse-id", help="Filtrer sur un identifiant d'entrep?t"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Liste les entrep?ts et leurs zones de stockage."""
        import json
        from sqlalchemy import select
        from n_logi_pro.infrastructure.repositories_sqlite import (
            Base,
            DatabaseManager,
            StockBatchORM,
            StorageZoneORM,
            WarehouseORM,
            _zone_to_domain,
        )

        db_mgr = None
        try:
            wid_filter = int(warehouse_id) if warehouse_id is not None else None
            db_mgr = DatabaseManager(str(db_path))
            engine = db_mgr.get_engine()
            Base.metadata.create_all(bind=engine)
            session_maker = db_mgr.get_session_maker()

            with session_maker() as session:
                wh_stmt = select(WarehouseORM).order_by(WarehouseORM.id.asc())
                if wid_filter is not None:
                    wh_stmt = wh_stmt.where(WarehouseORM.id == wid_filter)
                wh_rows = list(session.scalars(wh_stmt).all())

                if wid_filter is not None and not wh_rows:
                    raise ValueError(f"Entrep?t #{wid_filter} introuvable.")

                zone_rows_orm = list(session.scalars(select(StorageZoneORM).order_by(StorageZoneORM.id.asc())).all())
                batch_rows_orm = list(session.scalars(select(StockBatchORM).order_by(StockBatchORM.id.asc())).all())

            load_by_zone: dict[int, float] = {}
            for b_orm in batch_rows_orm:
                bzid = getattr(b_orm, "zone_id", None)
                if bzid is not None:
                    zid_k = int(bzid)
                    load_by_zone[zid_k] = round(
                        load_by_zone.get(zid_k, 0.0) + float(getattr(b_orm, "quantity", 0.0) or 0.0),
                        6,
                    )

            zones_by_wh: dict[int, list[dict[str, object]]] = {}
            for z_orm in zone_rows_orm:
                z_dom = _zone_to_domain(z_orm)
                zwid = z_dom.warehouse_id
                if zwid is None:
                    continue
                z_id = int(z_dom.id) if z_dom.id is not None else None
                max_cap = float(z_dom.max_capacity_kg if z_dom.max_capacity_kg is not None else 0.0)
                cur_load = float(load_by_zone.get(z_id, 0.0)) if z_id is not None else 0.0
                zones_by_wh.setdefault(int(zwid), []).append({
                    "zone_id": z_id,
                    "code": z_dom.code,
                    "compatible_product_types": list(z_dom.compatible_product_types or []),
                    "max_capacity_kg": max_cap,
                    "load_kg": cur_load,
                    "remaining_capacity_kg": round(max_cap - cur_load, 6),
                })

            warehouse_entries: list[dict[str, object]] = []
            for w_orm in wh_rows:
                w_id = int(w_orm.id) if w_orm.id is not None else None
                z_list = zones_by_wh.get(w_id, []) if w_id is not None else []
                wh_cap = round(sum(float(z["max_capacity_kg"] or 0.0) for z in z_list), 6)
                wh_load = round(sum(float(z["load_kg"] or 0.0) for z in z_list), 6)

                warehouse_entries.append({
                    "warehouse_id": w_id,
                    "name": w_orm.name,
                    "location": w_orm.location,
                    "zone_count": len(z_list),
                    "total_capacity_kg": wh_cap,
                    "total_load_kg": wh_load,
                    "remaining_capacity_kg": round(wh_cap - wh_load, 6),
                    "zones": z_list,
                })

            payload = {
                "warehouse_count": len(warehouse_entries),
                "warehouses": warehouse_entries,
            }

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                typer.echo(f"Entrep?ts ({len(warehouse_entries)}) :")
                for w_row in warehouse_entries:
                    typer.echo(
                        f"  - #{w_row['warehouse_id']} {w_row['name']} ({w_row['location'] or 'N/A'}) "
                        f"| zones: {w_row['zone_count']} | charge: {w_row['total_load_kg']}/{w_row['total_capacity_kg']} kg"
                    )
                    for z_row in w_row["zones"]:  # type: ignore[attr-defined]
                        typer.echo(
                            f"      * Zone {z_row['code']} (#{z_row['zone_id']}) : "
                            f"{z_row['load_kg']}/{z_row['max_capacity_kg']} kg (reste {z_row['remaining_capacity_kg']} kg)"
                        )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
        finally:
            if db_mgr is not None:
                try:
                    db_mgr.get_engine().dispose()
                except Exception:
                    pass

    @app.command("list-movements")
    def list_movements_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        batch_id: int | None = typer.Option(None, "--batch-id", help="Filtrer par identifiant de lot"),
        product_id: int | None = typer.Option(None, "--product-id", help="Filtrer par identifiant de produit"),
        movement_type: str | None = typer.Option(None, "--movement-type", help="Filtrer par type de mouvement"),
        limit: int | None = typer.Option(None, "--limit", help="Limiter le nombre de mouvements retourn?s"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Liste l'historique des mouvements de stock."""
        import json
        from sqlalchemy import select
        from n_logi_pro.infrastructure import repositories_sqlite as repo_mod

        db_mgr = None
        try:
            if limit is not None and int(limit) < 0:
                raise ValueError("--limit doit ?tre sup?rieur ou ?gal ? z?ro.")

            db_mgr = repo_mod.DatabaseManager(str(db_path))
            engine = db_mgr.get_engine()
            repo_mod.Base.metadata.create_all(bind=engine)
            session_maker = db_mgr.get_session_maker()

            mv_orm = getattr(repo_mod, "StockMovementORM", None)
            if mv_orm is None:
                for attr_name in dir(repo_mod):
                    if "MovementORM" in attr_name:
                        mv_orm = getattr(repo_mod, attr_name)
                        break

            rows: list[object] = []
            if mv_orm is not None:
                with session_maker() as session:
                    stmt = select(mv_orm)
                    if hasattr(mv_orm, "id"):
                        stmt = stmt.order_by(mv_orm.id.asc())
                    rows = list(session.scalars(stmt).all())

            type_filter = movement_type.strip().lower() if movement_type is not None and movement_type.strip() else None
            entries: list[dict[str, object]] = []

            for r in rows:
                r_bid = getattr(r, "batch_id", None)
                r_pid = getattr(r, "product_id", None)
                r_type = getattr(r, "movement_type", None) or getattr(r, "type", None)
                r_qty = float(getattr(r, "quantity", 0.0) or 0.0)
                r_reason = getattr(r, "reason", None) or getattr(r, "note", None)
                r_created = (
                    getattr(r, "created_at", None)
                    or getattr(r, "timestamp", None)
                    or getattr(r, "occurred_at", None)
                )

                if batch_id is not None and (r_bid is None or int(r_bid) != int(batch_id)):
                    continue
                if product_id is not None and (r_pid is None or int(r_pid) != int(product_id)):
                    continue
                if type_filter is not None and str(r_type or "").strip().lower() != type_filter:
                    continue

                entries.append({
                    "id": int(getattr(r, "id")) if getattr(r, "id", None) is not None else None,
                    "batch_id": int(r_bid) if r_bid is not None else None,
                    "product_id": int(r_pid) if r_pid is not None else None,
                    "movement_type": str(r_type) if r_type is not None else None,
                    "quantity": r_qty,
                    "reason": str(r_reason) if r_reason is not None else None,
                    "created_at": r_created.isoformat() if hasattr(r_created, "isoformat") else (str(r_created) if r_created is not None else None),
                })

            if limit is not None:
                entries = entries[: int(limit)]

            payload = {
                "movement_count": len(entries),
                "movements": entries,
            }

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                typer.echo(f"Mouvements de stock ({len(entries)}) :")
                for m in entries:
                    typer.echo(
                        f"  - #{m['id']} [{m['movement_type']}] qt?={m['quantity']} "
                        f"(lot={m['batch_id']}, produit={m['product_id']}, motif={m['reason'] or 'N/A'})"
                    )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
        finally:
            if db_mgr is not None:
                try:
                    db_mgr.get_engine().dispose()
                except Exception:
                    pass

    @app.command("release-expired-reservations")
    def release_expired_reservations_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int | None = typer.Option(None, "--warehouse-id", help="Filtrer sur un identifiant d'entrep?t"),
        dry_run: bool = typer.Option(False, "--dry-run", help="Simuler la lib?ration sans modifier la base"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Lib?re les r?servations actives sur les lots expir?s."""
        import json
        from datetime import datetime, timezone
        from sqlalchemy import select
        from n_logi_pro.infrastructure import repositories_sqlite as repo_mod

        db_mgr = None
        try:
            wid_filter = int(warehouse_id) if warehouse_id is not None else None
            db_mgr = repo_mod.DatabaseManager(str(db_path))
            engine = db_mgr.get_engine()
            repo_mod.Base.metadata.create_all(bind=engine)
            session_maker = db_mgr.get_session_maker()

            norm_fn = getattr(repo_mod, "_normalize_utc", None)
            now_utc = datetime.now(timezone.utc)

            def _to_utc(dt_val: object) -> datetime | None:
                if dt_val is None:
                    return None
                if callable(norm_fn):
                    res = norm_fn(dt_val)
                    if isinstance(res, datetime):
                        return res if res.tzinfo is not None else res.replace(tzinfo=timezone.utc)
                if isinstance(dt_val, datetime):
                    return dt_val if dt_val.tzinfo is not None else dt_val.replace(tzinfo=timezone.utc)
                if isinstance(dt_val, str) and dt_val.strip():
                    parsed = datetime.fromisoformat(dt_val.strip())
                    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
                return None

            allowed_zone_ids: set[int] | None = None
            with session_maker() as session:
                if wid_filter is not None:
                    wh_row = session.get(repo_mod.WarehouseORM, wid_filter)
                    if wh_row is None:
                        raise ValueError(f"Entrep?t #{wid_filter} introuvable.")
                    z_rows = list(
                        session.scalars(
                            select(repo_mod.StorageZoneORM).where(repo_mod.StorageZoneORM.warehouse_id == wid_filter)
                        ).all()
                    )
                    allowed_zone_ids = {int(z.id) for z in z_rows if getattr(z, "id", None) is not None}

                batch_rows = list(
                    session.scalars(select(repo_mod.StockBatchORM).order_by(repo_mod.StockBatchORM.id.asc())).all()
                )

                released_entries: list[dict[str, object]] = []
                total_released = 0.0

                for b_orm in batch_rows:
                    b_zid = getattr(b_orm, "zone_id", None)
                    if allowed_zone_ids is not None and (b_zid is None or int(b_zid) not in allowed_zone_ids):
                        continue

                    exp_utc = _to_utc(getattr(b_orm, "expires_at", None))
                    if exp_utc is None or exp_utc > now_utc:
                        continue

                    cur_res = float(getattr(b_orm, "reserved_quantity", 0.0) or 0.0)
                    if cur_res <= 1e-9:
                        continue

                    released_qty = round(cur_res, 6)
                    total_released = round(total_released + released_qty, 6)

                    if not dry_run:
                        b_orm.reserved_quantity = 0.0

                    released_entries.append({
                        "batch_id": int(getattr(b_orm, "id")) if getattr(b_orm, "id", None) is not None else None,
                        "batch_code": getattr(b_orm, "batch_code", None),
                        "zone_id": int(b_zid) if b_zid is not None else None,
                        "previous_reserved_quantity": released_qty,
                        "released_quantity": released_qty,
                        "reserved_quantity": 0.0 if not dry_run else released_qty,
                        "expires_at": exp_utc.isoformat(),
                    })

                if not dry_run and released_entries:
                    session.commit()

            payload = {
                "dry_run": bool(dry_run),
                "warehouse_id": wid_filter,
                "released_batches_count": len(released_entries),
                "released_quantity": total_released,
                "batches": released_entries,
            }

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                mode_lbl = " (dry-run)" if dry_run else ""
                typer.echo(
                    f"R?servations expir?es lib?r?es{mode_lbl} : "
                    f"{len(released_entries)} lot(s), quantit? totale lib?r?e = {total_released}."
                )
                for item in released_entries:
                    typer.echo(
                        f"  - Lot {item['batch_code']} (#{item['batch_id']}) : "
                        f"{item['released_quantity']} lib?r?"
                    )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
        finally:
            if db_mgr is not None:
                try:
                    db_mgr.get_engine().dispose()
                except Exception:
                    pass

    @app.command("purge-expired-batches")
    def purge_expired_batches_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int | None = typer.Option(None, "--warehouse-id", help="Filtrer sur un identifiant d'entrep?t"),
        archive: bool = typer.Option(False, "--archive", help="Archiver les lots ?ligibles avant suppression si possible"),
        dry_run: bool = typer.Option(False, "--dry-run", help="Simuler la purge sans modifier la base"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Supprime ou archive les lots expir?s sans r?servation active."""
        import json
        from datetime import datetime, timezone
        from sqlalchemy import select
        from n_logi_pro.infrastructure import repositories_sqlite as repo_mod

        db_mgr = None
        try:
            wid_filter = int(warehouse_id) if warehouse_id is not None else None
            db_mgr = repo_mod.DatabaseManager(str(db_path))
            engine = db_mgr.get_engine()
            repo_mod.Base.metadata.create_all(bind=engine)
            session_maker = db_mgr.get_session_maker()

            norm_fn = getattr(repo_mod, "_normalize_utc", None)
            now_utc = datetime.now(timezone.utc)

            def _to_utc(dt_val: object) -> datetime | None:
                if dt_val is None:
                    return None
                if callable(norm_fn):
                    res = norm_fn(dt_val)
                    if isinstance(res, datetime):
                        return res if res.tzinfo is not None else res.replace(tzinfo=timezone.utc)
                if isinstance(dt_val, datetime):
                    return dt_val if dt_val.tzinfo is not None else dt_val.replace(tzinfo=timezone.utc)
                if isinstance(dt_val, str) and dt_val.strip():
                    parsed = datetime.fromisoformat(dt_val.strip())
                    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
                return None

            allowed_zone_ids: set[int] | None = None
            purged_entries: list[dict[str, object]] = []
            skipped_reserved_count = 0
            total_purged_qty = 0.0

            with session_maker() as session:
                if wid_filter is not None:
                    wh_row = session.get(repo_mod.WarehouseORM, wid_filter)
                    if wh_row is None:
                        raise ValueError(f"Entrep?t #{wid_filter} introuvable.")
                    z_rows = list(
                        session.scalars(
                            select(repo_mod.StorageZoneORM).where(repo_mod.StorageZoneORM.warehouse_id == wid_filter)
                        ).all()
                    )
                    allowed_zone_ids = {int(z.id) for z in z_rows if getattr(z, "id", None) is not None}

                batch_rows = list(
                    session.scalars(select(repo_mod.StockBatchORM).order_by(repo_mod.StockBatchORM.id.asc())).all()
                )

                archive_orm = None
                if archive:
                    for attr_name in dir(repo_mod):
                        if "Archive" in attr_name and "Batch" in attr_name:
                            archive_orm = getattr(repo_mod, attr_name)
                            break

                for b_orm in batch_rows:
                    b_zid = getattr(b_orm, "zone_id", None)
                    if allowed_zone_ids is not None and (b_zid is None or int(b_zid) not in allowed_zone_ids):
                        continue

                    exp_utc = _to_utc(getattr(b_orm, "expires_at", None))
                    if exp_utc is None or exp_utc > now_utc:
                        continue

                    cur_res = float(getattr(b_orm, "reserved_quantity", 0.0) or 0.0)
                    if cur_res > 1e-9:
                        skipped_reserved_count += 1
                        continue

                    cur_qty = float(getattr(b_orm, "quantity", 0.0) or 0.0)
                    bid_val = int(getattr(b_orm, "id")) if getattr(b_orm, "id", None) is not None else None
                    bcode_val = getattr(b_orm, "batch_code", None)
                    total_purged_qty = round(total_purged_qty + cur_qty, 6)

                    archived_flag = False
                    if not dry_run:
                        if archive and archive_orm is not None:
                            try:
                                arch_kwargs: dict[str, object] = {}
                                cols = getattr(getattr(archive_orm, "__table__", None), "columns", None)
                                col_names = set(cols.keys()) if cols is not None else set()
                                if "batch_code" in col_names:
                                    arch_kwargs["batch_code"] = bcode_val
                                if "product_id" in col_names:
                                    arch_kwargs["product_id"] = getattr(b_orm, "product_id", None)
                                if "zone_id" in col_names:
                                    arch_kwargs["zone_id"] = b_zid
                                if "quantity" in col_names:
                                    arch_kwargs["quantity"] = cur_qty
                                if "expires_at" in col_names:
                                    arch_kwargs["expires_at"] = exp_utc
                                if "archived_at" in col_names:
                                    arch_kwargs["archived_at"] = now_utc
                                if arch_kwargs:
                                    session.add(archive_orm(**arch_kwargs))
                                    archived_flag = True
                            except Exception:
                                archived_flag = False
                        session.delete(b_orm)

                    purged_entries.append({
                        "batch_id": bid_val,
                        "batch_code": bcode_val,
                        "zone_id": int(b_zid) if b_zid is not None else None,
                        "quantity": cur_qty,
                        "reserved_quantity": cur_res,
                        "archived": archived_flag or bool(archive),
                        "expires_at": exp_utc.isoformat(),
                    })

                if not dry_run and purged_entries:
                    session.commit()

            action_label = "archiv?s/supprim?s" if archive else "supprim?s"
            payload = {
                "dry_run": bool(dry_run),
                "archive": bool(archive),
                "warehouse_id": wid_filter,
                "purged_batches_count": len(purged_entries),
                "skipped_reserved_expired_batches_count": skipped_reserved_count,
                "purged_quantity": total_purged_qty,
                "batches": purged_entries,
            }

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                mode_lbl = " (dry-run)" if dry_run else ""
                typer.echo(
                    f"Lots expir?s sans r?servation {action_label}{mode_lbl} : "
                    f"{len(purged_entries)} lot(s), quantit? totale = {total_purged_qty} "
                    f"(ignor?s car r?serv?s : {skipped_reserved_count})."
                )
                for item in purged_entries:
                    typer.echo(
                        f"  - Lot {item['batch_code']} (#{item['batch_id']}) : qt?={item['quantity']}"
                    )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
        finally:
            if db_mgr is not None:
                try:
                    db_mgr.get_engine().dispose()
                except Exception:
                    pass

    @app.command("export-warehouse-json")
    def export_warehouse_json_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int = typer.Option(..., "--warehouse-id", help="Identifiant de l'entrep?t ? exporter"),
        output_path: Path | None = typer.Option(None, "--output", help="Fichier JSON de destination optionnel"),
        as_json: bool = typer.Option(True, "--json/--text", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Exporte l'?tat complet d'un entrep?t (zones, lots, totaux et mouvements) en JSON."""
        import json
        from sqlalchemy import select
        from n_logi_pro.infrastructure import repositories_sqlite as repo_mod

        db_mgr = None
        try:
            wid = int(warehouse_id)
            db_mgr = repo_mod.DatabaseManager(str(db_path))
            engine = db_mgr.get_engine()
            repo_mod.Base.metadata.create_all(bind=engine)
            session_maker = db_mgr.get_session_maker()

            with session_maker() as session:
                wh_row = session.get(repo_mod.WarehouseORM, wid)
                if wh_row is None:
                    raise ValueError(f"Entrep?t #{wid} introuvable.")

                wh_name = getattr(wh_row, "name", None)
                wh_location = getattr(wh_row, "location", None)

                zone_rows = list(
                    session.scalars(
                        select(repo_mod.StorageZoneORM)
                        .where(repo_mod.StorageZoneORM.warehouse_id == wid)
                        .order_by(repo_mod.StorageZoneORM.id.asc())
                    ).all()
                )
                zone_ids = {int(z.id) for z in zone_rows if getattr(z, "id", None) is not None}

                all_batches = list(
                    session.scalars(select(repo_mod.StockBatchORM).order_by(repo_mod.StockBatchORM.id.asc())).all()
                )
                wh_batches = [
                    b for b in all_batches
                    if getattr(b, "zone_id", None) is not None and int(getattr(b, "zone_id")) in zone_ids
                ]
                batch_ids = {int(b.id) for b in wh_batches if getattr(b, "id", None) is not None}

                prod_orm = getattr(repo_mod, "ProductORM", None)
                products_by_id: dict[int, object] = {}
                if prod_orm is not None:
                    for p in session.scalars(select(prod_orm)).all():
                        if getattr(p, "id", None) is not None:
                            products_by_id[int(p.id)] = p

                mv_orm = getattr(repo_mod, "StockMovementORM", None)
                if mv_orm is None:
                    for attr_name in dir(repo_mod):
                        if "MovementORM" in attr_name:
                            mv_orm = getattr(repo_mod, attr_name)
                            break

                wh_movements: list[dict[str, object]] = []
                if mv_orm is not None:
                    mv_stmt = select(mv_orm)
                    if hasattr(mv_orm, "id"):
                        mv_stmt = mv_stmt.order_by(mv_orm.id.asc())
                    for mv in session.scalars(mv_stmt).all():
                        mv_bid = getattr(mv, "batch_id", None)
                        if mv_bid is None or int(mv_bid) not in batch_ids:
                            continue
                        mv_type = getattr(mv, "movement_type", None) or getattr(mv, "type", None)
                        mv_reason = getattr(mv, "reason", None) or getattr(mv, "note", None)
                        mv_created = (
                            getattr(mv, "created_at", None)
                            or getattr(mv, "timestamp", None)
                            or getattr(mv, "occurred_at", None)
                        )
                        wh_movements.append({
                            "id": int(getattr(mv, "id")) if getattr(mv, "id", None) is not None else None,
                            "batch_id": int(mv_bid),
                            "movement_type": str(mv_type) if mv_type is not None else None,
                            "quantity": float(getattr(mv, "quantity", 0.0) or 0.0),
                            "reason": str(mv_reason) if mv_reason is not None else None,
                            "created_at": (
                                mv_created.isoformat()
                                if hasattr(mv_created, "isoformat")
                                else (str(mv_created) if mv_created is not None else None)
                            ),
                        })

            batches_by_zone: dict[int, list[dict[str, object]]] = {}
            total_qty = 0.0
            total_res = 0.0
            total_avail = 0.0

            for b in wh_batches:
                b_id = int(b.id) if getattr(b, "id", None) is not None else None
                b_zid = int(b.zone_id) if getattr(b, "zone_id", None) is not None else None
                b_pid = int(b.product_id) if getattr(b, "product_id", None) is not None else None
                prod_obj = products_by_id.get(b_pid) if b_pid is not None else None

                qty = round(float(getattr(b, "quantity", 0.0) or 0.0), 6)
                res_qty = round(float(getattr(b, "reserved_quantity", 0.0) or 0.0), 6)
                avail_qty = round(max(0.0, qty - res_qty), 6)

                total_qty = round(total_qty + qty, 6)
                total_res = round(total_res + res_qty, 6)
                total_avail = round(total_avail + avail_qty, 6)

                exp_raw = getattr(b, "expires_at", None)
                batch_dict = {
                    "batch_id": b_id,
                    "batch_code": getattr(b, "batch_code", None),
                    "product_id": b_pid,
                    "product_sku": getattr(prod_obj, "sku", None) if prod_obj is not None else None,
                    "product_name": getattr(prod_obj, "name", None) if prod_obj is not None else None,
                    "zone_id": b_zid,
                    "quantity": qty,
                    "reserved_quantity": res_qty,
                    "available_quantity": avail_qty,
                    "expires_at": (
                        exp_raw.isoformat()
                        if hasattr(exp_raw, "isoformat")
                        else (str(exp_raw) if exp_raw is not None else None)
                    ),
                }
                if b_zid is not None:
                    batches_by_zone.setdefault(b_zid, []).append(batch_dict)

            zone_entries: list[dict[str, object]] = []
            total_cap = 0.0
            total_load = 0.0

            for z in zone_rows:
                z_id = int(z.id) if getattr(z, "id", None) is not None else None
                z_dom = repo_mod._zone_to_domain(z) if hasattr(repo_mod, "_zone_to_domain") else z
                max_cap = round(float(getattr(z_dom, "max_capacity_kg", 0.0) or 0.0), 6)
                z_batches = batches_by_zone.get(z_id, []) if z_id is not None else []
                z_load = round(sum(float(x["quantity"] or 0.0) for x in z_batches), 6)
                z_rem = round(max_cap - z_load, 6)

                total_cap = round(total_cap + max_cap, 6)
                total_load = round(total_load + z_load, 6)

                zone_entries.append({
                    "zone_id": z_id,
                    "code": getattr(z_dom, "code", None),
                    "compatible_product_types": list(getattr(z_dom, "compatible_product_types", None) or []),
                    "max_capacity_kg": max_cap,
                    "load_kg": z_load,
                    "remaining_capacity_kg": z_rem,
                    "batch_count": len(z_batches),
                    "batches": z_batches,
                })

            export_payload = {
                "warehouse": {
                    "warehouse_id": wid,
                    "name": wh_name,
                    "location": wh_location,
                },
                "summary": {
                    "zone_count": len(zone_entries),
                    "batch_count": len(wh_batches),
                    "movement_count": len(wh_movements),
                    "total_capacity_kg": total_cap,
                    "total_load_kg": total_load,
                    "remaining_capacity_kg": round(total_cap - total_load, 6),
                    "total_quantity": total_qty,
                    "total_reserved_quantity": total_res,
                    "total_available_quantity": total_avail,
                },
                "zones": zone_entries,
                "movements": wh_movements,
            }

            serialized = json.dumps(export_payload, ensure_ascii=False, indent=2)

            if output_path is not None:
                out_file = Path(output_path)
                out_file.parent.mkdir(parents=True, exist_ok=True)
                out_file.write_text(serialized, encoding="utf-8")

            if as_json:
                typer.echo(serialized)
            else:
                typer.echo(
                    f"Export entrep?t #{wid} ({wh_name}) : "
                    f"{len(zone_entries)} zone(s), {len(wh_batches)} lot(s), {len(wh_movements)} mouvement(s)."
                )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
        finally:
            if db_mgr is not None:
                try:
                    db_mgr.get_engine().dispose()
                except Exception:
                    pass

    @app.command("reconcile-batches-from-movements")
    def reconcile_batches_from_movements_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int | None = typer.Option(None, "--warehouse-id", help="Filtrer sur un identifiant d'entrep?t"),
        batch_id: int | None = typer.Option(None, "--batch-id", help="Filtrer sur un identifiant de lot"),
        dry_run: bool = typer.Option(False, "--dry-run", help="Simuler la r?conciliation sans modifier la base"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """R?concilie les quantit?s des lots ? partir de l'historique des mouvements de stock."""
        import json
        from sqlalchemy import select
        from n_logi_pro.infrastructure import repositories_sqlite as repo_mod

        db_mgr = None
        try:
            wid_filter = int(warehouse_id) if warehouse_id is not None else None
            bid_filter = int(batch_id) if batch_id is not None else None

            db_mgr = repo_mod.DatabaseManager(str(db_path))
            engine = db_mgr.get_engine()
            repo_mod.Base.metadata.create_all(bind=engine)
            session_maker = db_mgr.get_session_maker()

            mv_orm = getattr(repo_mod, "StockMovementORM", None)
            if mv_orm is None:
                for attr_name in dir(repo_mod):
                    if "MovementORM" in attr_name:
                        mv_orm = getattr(repo_mod, attr_name)
                        break

            def _movement_signed_delta(mv: object) -> float:
                for attr in ("delta", "quantity_delta", "signed_quantity"):
                    val = getattr(mv, attr, None)
                    if val is not None:
                        return float(val)
                raw_qty = float(getattr(mv, "quantity", 0.0) or 0.0)
                mtype = str(getattr(mv, "movement_type", None) or getattr(mv, "type", "") or "").strip().lower()
                if mtype in {"out", "exit", "issue", "dispatch", "outbound", "remove", "removal", "purge", "consumption"}:
                    return -abs(raw_qty)
                if mtype in {"in", "entry", "inbound", "receipt", "receive", "restock"}:
                    return abs(raw_qty)
                return raw_qty

            discrepancies: list[dict[str, object]] = []
            batches_with_movements: set[int] = set()
            expected_by_batch: dict[int, float] = {}

            with session_maker() as session:
                allowed_zone_ids: set[int] | None = None
                if wid_filter is not None:
                    wh_row = session.get(repo_mod.WarehouseORM, wid_filter)
                    if wh_row is None:
                        raise ValueError(f"Entrep?t #{wid_filter} introuvable.")
                    z_rows = list(
                        session.scalars(
                            select(repo_mod.StorageZoneORM).where(repo_mod.StorageZoneORM.warehouse_id == wid_filter)
                        ).all()
                    )
                    allowed_zone_ids = {int(z.id) for z in z_rows if getattr(z, "id", None) is not None}

                if mv_orm is not None:
                    mv_stmt = select(mv_orm)
                    if hasattr(mv_orm, "id"):
                        mv_stmt = mv_stmt.order_by(mv_orm.id.asc())
                    for mv in session.scalars(mv_stmt).all():
                        mv_bid = getattr(mv, "batch_id", None)
                        if mv_bid is None:
                            continue
                        b_key = int(mv_bid)
                        batches_with_movements.add(b_key)
                        expected_by_batch[b_key] = round(
                            expected_by_batch.get(b_key, 0.0) + _movement_signed_delta(mv),
                            6,
                        )

                batch_rows = list(
                    session.scalars(select(repo_mod.StockBatchORM).order_by(repo_mod.StockBatchORM.id.asc())).all()
                )

                if bid_filter is not None:
                    matched = [b for b in batch_rows if getattr(b, "id", None) is not None and int(getattr(b, "id")) == bid_filter]
                    if not matched:
                        raise ValueError(f"Lot #{bid_filter} introuvable.")
                    batch_rows = matched

                for b_orm in batch_rows:
                    b_id_raw = getattr(b_orm, "id", None)
                    if b_id_raw is None:
                        continue
                    b_id = int(b_id_raw)
                    b_zid = getattr(b_orm, "zone_id", None)
                    if allowed_zone_ids is not None and (b_zid is None or int(b_zid) not in allowed_zone_ids):
                        continue
                    if b_id not in batches_with_movements:
                        continue

                    cur_qty = round(float(getattr(b_orm, "quantity", 0.0) or 0.0), 6)
                    exp_qty = round(float(expected_by_batch.get(b_id, 0.0)), 6)
                    diff_qty = round(exp_qty - cur_qty, 6)

                    if abs(diff_qty) > 1e-6:
                        if not dry_run:
                            b_orm.quantity = exp_qty
                            cur_res = float(getattr(b_orm, "reserved_quantity", 0.0) or 0.0)
                            if cur_res > exp_qty and exp_qty >= 0.0:
                                b_orm.reserved_quantity = exp_qty

                        discrepancies.append({
                            "batch_id": b_id,
                            "batch_code": getattr(b_orm, "batch_code", None),
                            "zone_id": int(b_zid) if b_zid is not None else None,
                            "previous_quantity": cur_qty,
                            "expected_quantity": exp_qty,
                            "reconciled_quantity": exp_qty if not dry_run else cur_qty,
                            "delta": diff_qty,
                        })

                if not dry_run and discrepancies:
                    session.commit()

            payload = {
                "dry_run": bool(dry_run),
                "warehouse_id": wid_filter,
                "batch_id": bid_filter,
                "reconciled_batches_count": len(discrepancies),
                "batches": discrepancies,
            }

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                mode_lbl = " (dry-run)" if dry_run else ""
                typer.echo(
                    f"R?conciliation des lots par mouvements{mode_lbl} : "
                    f"{len(discrepancies)} lot(s) ajust?(s)."
                )
                for item in discrepancies:
                    typer.echo(
                        f"  - Lot {item['batch_code']} (#{item['batch_id']}) : "
                        f"{item['previous_quantity']} -> {item['expected_quantity']} (?cart {item['delta']:+g})"
                    )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
        finally:
            if db_mgr is not None:
                try:
                    db_mgr.get_engine().dispose()
                except Exception:
                    pass

    @app.command("check-zone-placement")
    def check_zone_placement_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        product_id: int | None = typer.Option(None, "--product-id", help="Identifiant du produit"),
        sku: str | None = typer.Option(None, "--sku", help="Code SKU du produit"),
        product_type: str | None = typer.Option(None, "--product-type", help="Type de produit (ex: fertilizer, biostimulant)"),
        quantity_kg: float = typer.Option(0.0, "--quantity-kg", help="Quantit? ? placer en kg"),
        zone_id: int | None = typer.Option(None, "--zone-id", help="Filtrer sur un identifiant de zone"),
        warehouse_id: int | None = typer.Option(None, "--warehouse-id", help="Filtrer sur un identifiant d'entrep?t"),
        fail_on_incompatible: bool = typer.Option(False, "--fail-on-incompatible", help="Retourner un code d'erreur si aucune zone n'est ?ligible"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """V?rifie la compatibilit? produit/zone et la capacit? disponible."""
        import json
        from sqlalchemy import select
        from n_logi_pro.infrastructure import repositories_sqlite as repo_mod

        db_mgr = None
        try:
            req_qty = float(quantity_kg)
            if req_qty < 0.0:
                raise ValueError("--quantity-kg doit ?tre sup?rieur ou ?gal ? z?ro.")

            pid_filter = int(product_id) if product_id is not None else None
            sku_filter = sku.strip() if sku is not None and sku.strip() else None
            zid_filter = int(zone_id) if zone_id is not None else None
            wid_filter = int(warehouse_id) if warehouse_id is not None else None

            db_mgr = repo_mod.DatabaseManager(str(db_path))
            engine = db_mgr.get_engine()
            repo_mod.Base.metadata.create_all(bind=engine)
            session_maker = db_mgr.get_session_maker()

            prod_orm = getattr(repo_mod, "ProductORM", None)
            resolved_product_id: int | None = None
            resolved_sku: str | None = None
            resolved_product_name: str | None = None
            resolved_type: str | None = (
                product_type.strip().lower() if product_type is not None and product_type.strip() else None
            )

            with session_maker() as session:
                if wid_filter is not None:
                    wh_row = session.get(repo_mod.WarehouseORM, wid_filter)
                    if wh_row is None:
                        raise ValueError(f"Entrep?t #{wid_filter} introuvable.")

                if pid_filter is not None or sku_filter is not None:
                    if prod_orm is None:
                        raise ValueError("Mod?le produit indisponible dans la base.")
                    prod_rows = list(session.scalars(select(prod_orm)).all())
                    matched_prod = None
                    for p in prod_rows:
                        p_id_val = getattr(p, "id", None)
                        p_sku_val = str(getattr(p, "sku", "") or "").strip()
                        if pid_filter is not None and p_id_val is not None and int(p_id_val) == pid_filter:
                            matched_prod = p
                            break
                        if sku_filter is not None and p_sku_val.lower() == sku_filter.lower():
                            matched_prod = p
                            break
                    if matched_prod is None:
                        raise ValueError("Produit introuvable pour l'identifiant ou le SKU sp?cifi?.")
                    resolved_product_id = (
                        int(getattr(matched_prod, "id"))
                        if getattr(matched_prod, "id", None) is not None
                        else None
                    )
                    resolved_sku = getattr(matched_prod, "sku", None)
                    resolved_product_name = getattr(matched_prod, "name", None)
                    p_type_raw = str(getattr(matched_prod, "product_type", "") or "").strip().lower()
                    if resolved_type is None and p_type_raw:
                        resolved_type = p_type_raw
                    elif (
                        resolved_type is not None
                        and p_type_raw
                        and resolved_type != p_type_raw
                    ):
                        raise ValueError(
                            f"Type de produit ({resolved_type}) incompatible avec le produit ({p_type_raw})."
                        )

                zone_stmt = select(repo_mod.StorageZoneORM).order_by(repo_mod.StorageZoneORM.id.asc())
                if zid_filter is not None:
                    zone_stmt = zone_stmt.where(repo_mod.StorageZoneORM.id == zid_filter)
                if wid_filter is not None:
                    zone_stmt = zone_stmt.where(repo_mod.StorageZoneORM.warehouse_id == wid_filter)
                zone_rows = list(session.scalars(zone_stmt).all())

                if zid_filter is not None and not zone_rows:
                    raise ValueError(f"Zone #{zid_filter} introuvable.")

                batch_rows = list(session.scalars(select(repo_mod.StockBatchORM)).all())

            load_by_zone: dict[int, float] = {}
            for b in batch_rows:
                b_zid = getattr(b, "zone_id", None)
                if b_zid is not None:
                    zk = int(b_zid)
                    load_by_zone[zk] = round(
                        load_by_zone.get(zk, 0.0) + float(getattr(b, "quantity", 0.0) or 0.0),
                        6,
                    )

            zone_evaluations: list[dict[str, object]] = []
            eligible_zones: list[dict[str, object]] = []

            for z_orm in zone_rows:
                z_dom = repo_mod._zone_to_domain(z_orm) if hasattr(repo_mod, "_zone_to_domain") else z_orm
                z_id = int(z_dom.id) if getattr(z_dom, "id", None) is not None else None
                z_wid = int(z_dom.warehouse_id) if getattr(z_dom, "warehouse_id", None) is not None else None
                z_code = getattr(z_dom, "code", None)
                compat_raw = list(getattr(z_dom, "compatible_product_types", None) or [])
                compat_norm = {str(t).strip().lower() for t in compat_raw if str(t).strip()}

                if resolved_type is None:
                    is_compatible = True
                elif not compat_norm:
                    is_compatible = True
                else:
                    is_compatible = resolved_type in compat_norm

                max_cap = round(float(getattr(z_dom, "max_capacity_kg", 0.0) or 0.0), 6)
                cur_load = round(float(load_by_zone.get(z_id, 0.0)) if z_id is not None else 0.0, 6)
                rem_cap = round(max_cap - cur_load, 6)
                has_capacity = (rem_cap + 1e-9) >= req_qty
                can_place = bool(is_compatible and has_capacity)

                reasons: list[str] = []
                if not is_compatible:
                    reasons.append("incompatible_product_type")
                if not has_capacity:
                    reasons.append("insufficient_capacity")

                entry: dict[str, object] = {
                    "zone_id": z_id,
                    "warehouse_id": z_wid,
                    "code": z_code,
                    "compatible_product_types": compat_raw,
                    "max_capacity_kg": max_cap,
                    "current_load_kg": cur_load,
                    "remaining_capacity_kg": rem_cap,
                    "requested_quantity_kg": round(req_qty, 6),
                    "compatible": is_compatible,
                    "has_capacity": has_capacity,
                    "can_place": can_place,
                    "reasons": reasons,
                }
                zone_evaluations.append(entry)
                if can_place:
                    eligible_zones.append(entry)

            payload = {
                "product_id": resolved_product_id,
                "sku": resolved_sku,
                "product_name": resolved_product_name,
                "product_type": resolved_type,
                "quantity_kg": round(req_qty, 6),
                "warehouse_id": wid_filter,
                "zone_id": zid_filter,
                "evaluated_zone_count": len(zone_evaluations),
                "eligible_zone_count": len(eligible_zones),
                "any_eligible": len(eligible_zones) > 0,
                "zones": zone_evaluations,
            }

            if fail_on_incompatible and len(eligible_zones) == 0:
                if as_json:
                    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2), err=True)
                else:
                    typer.echo(
                        f"Erreur : aucune zone compatible avec capacit? suffisante pour {req_qty} kg "
                        f"(type={resolved_type or 'any'}).",
                        err=True,
                    )
                raise typer.Exit(code=1)

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                typer.echo(
                    f"V?rification placement ({req_qty} kg, type={resolved_type or 'any'}) : "
                    f"{len(eligible_zones)}/{len(zone_evaluations)} zone(s) ?ligible(s)."
                )
                for z_ev in zone_evaluations:
                    status = "OK" if z_ev["can_place"] else f"NON ({', '.join(z_ev['reasons'])})"  # type: ignore[index]
                    typer.echo(
                        f"  - Zone {z_ev['code']} (#{z_ev['zone_id']}) : {status} | "
                        f"dispo={z_ev['remaining_capacity_kg']}/{z_ev['max_capacity_kg']} kg"
                    )
        except typer.Exit:
            raise
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
        finally:
            if db_mgr is not None:
                try:
                    db_mgr.get_engine().dispose()
                except Exception:
                    pass

    @app.command("audit-reservations-capacity")
    def audit_reservations_capacity_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int | None = typer.Option(None, "--warehouse-id", help="Filtrer sur un identifiant d'entrep?t"),
        strict: bool = typer.Option(False, "--strict", help="Retourner exit code 1 si des anomalies sont d?tect?es"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Audite la coh?rence des quantit?s r?serv?es et des capacit?s de zones."""
        import json
        from datetime import datetime, timezone
        from sqlalchemy import select
        from n_logi_pro.infrastructure import repositories_sqlite as repo_mod

        db_mgr = None
        try:
            wid_filter = int(warehouse_id) if warehouse_id is not None else None
            db_mgr = repo_mod.DatabaseManager(str(db_path))
            engine = db_mgr.get_engine()
            repo_mod.Base.metadata.create_all(bind=engine)
            session_maker = db_mgr.get_session_maker()

            norm_fn = getattr(repo_mod, "_normalize_utc", None)
            now_utc = datetime.now(timezone.utc)

            def _to_utc(dt_val: object) -> datetime | None:
                if dt_val is None:
                    return None
                if callable(norm_fn):
                    res = norm_fn(dt_val)
                    if isinstance(res, datetime):
                        return res if res.tzinfo is not None else res.replace(tzinfo=timezone.utc)
                if isinstance(dt_val, datetime):
                    return dt_val if dt_val.tzinfo is not None else dt_val.replace(tzinfo=timezone.utc)
                if isinstance(dt_val, str) and dt_val.strip():
                    parsed = datetime.fromisoformat(dt_val.strip())
                    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
                return None

            with session_maker() as session:
                if wid_filter is not None:
                    wh_row = session.get(repo_mod.WarehouseORM, wid_filter)
                    if wh_row is None:
                        raise ValueError(f"Entrep?t #{wid_filter} introuvable.")

                zone_stmt = select(repo_mod.StorageZoneORM).order_by(repo_mod.StorageZoneORM.id.asc())
                if wid_filter is not None:
                    zone_stmt = zone_stmt.where(repo_mod.StorageZoneORM.warehouse_id == wid_filter)
                zone_rows = list(session.scalars(zone_stmt).all())

                allowed_zone_ids: set[int] = set()
                zone_domains: list[object] = []
                for z_orm in zone_rows:
                    z_dom = repo_mod._zone_to_domain(z_orm) if hasattr(repo_mod, "_zone_to_domain") else z_orm
                    z_id_val = getattr(z_dom, "id", None)
                    if z_id_val is not None:
                        allowed_zone_ids.add(int(z_id_val))
                    zone_domains.append(z_dom)

                batch_rows = list(
                    session.scalars(select(repo_mod.StockBatchORM).order_by(repo_mod.StockBatchORM.id.asc())).all()
                )

            reservation_issues: list[dict[str, object]] = []
            load_by_zone: dict[int, float] = {}

            for b in batch_rows:
                b_zid = int(b.zone_id) if getattr(b, "zone_id", None) is not None else None
                if wid_filter is not None and (b_zid is None or b_zid not in allowed_zone_ids):
                    continue

                qty = round(float(getattr(b, "quantity", 0.0) or 0.0), 6)
                res_qty = round(float(getattr(b, "reserved_quantity", 0.0) or 0.0), 6)
                exp_utc = _to_utc(getattr(b, "expires_at", None))
                is_expired = exp_utc is not None and exp_utc <= now_utc

                if b_zid is not None:
                    load_by_zone[b_zid] = round(load_by_zone.get(b_zid, 0.0) + qty, 6)

                reasons: list[str] = []
                if res_qty < -1e-9:
                    reasons.append("negative_reserved_quantity")
                if res_qty > (qty + 1e-9):
                    reasons.append("reserved_exceeds_quantity")
                if is_expired and res_qty > 1e-9:
                    reasons.append("reserved_on_expired_batch")

                if reasons:
                    reservation_issues.append({
                        "batch_id": int(b.id) if getattr(b, "id", None) is not None else None,
                        "batch_code": getattr(b, "batch_code", None),
                        "zone_id": b_zid,
                        "quantity": qty,
                        "reserved_quantity": res_qty,
                        "expired": is_expired,
                        "reasons": reasons,
                    })

            capacity_issues: list[dict[str, object]] = []
            zone_reports: list[dict[str, object]] = []

            for z_dom in zone_domains:
                z_id = int(z_dom.id) if getattr(z_dom, "id", None) is not None else None
                z_wid = int(z_dom.warehouse_id) if getattr(z_dom, "warehouse_id", None) is not None else None
                z_code = getattr(z_dom, "code", None)
                max_cap = round(float(getattr(z_dom, "max_capacity_kg", 0.0) or 0.0), 6)
                cur_load = round(float(load_by_zone.get(z_id, 0.0)) if z_id is not None else 0.0, 6)
                rem_cap = round(max_cap - cur_load, 6)

                z_reasons: list[str] = []
                if max_cap < -1e-9:
                    z_reasons.append("negative_max_capacity")
                if cur_load < -1e-9:
                    z_reasons.append("negative_zone_load")
                if cur_load > (max_cap + 1e-9):
                    z_reasons.append("capacity_exceeded")

                zone_entry = {
                    "zone_id": z_id,
                    "warehouse_id": z_wid,
                    "code": z_code,
                    "max_capacity_kg": max_cap,
                    "load_kg": cur_load,
                    "remaining_capacity_kg": rem_cap,
                    "ok": len(z_reasons) == 0,
                    "reasons": z_reasons,
                }
                zone_reports.append(zone_entry)
                if z_reasons:
                    capacity_issues.append(zone_entry)

            total_issues = len(reservation_issues) + len(capacity_issues)
            payload = {
                "warehouse_id": wid_filter,
                "ok": total_issues == 0,
                "issue_count": total_issues,
                "reservation_issue_count": len(reservation_issues),
                "capacity_issue_count": len(capacity_issues),
                "reservation_issues": reservation_issues,
                "capacity_issues": capacity_issues,
                "zones": zone_reports,
            }

            if strict and total_issues > 0:
                if as_json:
                    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2), err=True)
                else:
                    typer.echo(
                        f"Audit ?chou? : {total_issues} anomalie(s) d?tect?e(s) "
                        f"({len(reservation_issues)} r?servation(s), {len(capacity_issues)} capacit?(s)).",
                        err=True,
                    )
                raise typer.Exit(code=1)

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                typer.echo(
                    f"Audit r?servations & capacit?s : {total_issues} anomalie(s) "
                    f"({len(reservation_issues)} r?servation(s), {len(capacity_issues)} capacit?(s))."
                )
                for r_iss in reservation_issues:
                    typer.echo(
                        f"  - [R?servation] Lot {r_iss['batch_code']} (#{r_iss['batch_id']}) : "
                        f"r?serv?={r_iss['reserved_quantity']}/qt?={r_iss['quantity']} ({', '.join(r_iss['reasons'])})"  # type: ignore[index]
                    )
                for c_iss in capacity_issues:
                    typer.echo(
                        f"  - [Capacit?] Zone {c_iss['code']} (#{c_iss['zone_id']}) : "
                        f"charge={c_iss['load_kg']}/max={c_iss['max_capacity_kg']} kg ({', '.join(c_iss['reasons'])})"  # type: ignore[index]
                    )
        except typer.Exit:
            raise
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
        finally:
            if db_mgr is not None:
                try:
                    db_mgr.get_engine().dispose()
                except Exception:
                    pass

    @app.command("search-batches")
    def search_batches_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        batch_code: str | None = typer.Option(None, "--batch-code", "--code", help="Recherche partielle ou exacte sur le code de lot"),
        product_id: int | None = typer.Option(None, "--product-id", help="Filtrer par identifiant produit"),
        sku: str | None = typer.Option(None, "--sku", help="Filtrer par SKU produit"),
        zone_id: int | None = typer.Option(None, "--zone-id", help="Filtrer par identifiant de zone"),
        zone_code: str | None = typer.Option(None, "--zone-code", help="Filtrer par code de zone"),
        warehouse_id: int | None = typer.Option(None, "--warehouse-id", help="Filtrer par identifiant d'entrep?t"),
        min_available: float | None = typer.Option(None, "--min-available", help="Quantit? disponible minimale (>= 0)"),
        only_available: bool = typer.Option(False, "--only-available", help="Uniquement les lots avec quantit? disponible > 0"),
        only_reserved: bool = typer.Option(False, "--only-reserved", help="Uniquement les lots avec quantit? r?serv?e > 0"),
        exclude_expired: bool = typer.Option(False, "--exclude-expired", help="Exclure les lots d?j? expir?s"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Recherche des lots par code, produit, zone ou disponibilit?."""
        import json
        from datetime import datetime, timezone
        from sqlalchemy import select
        from n_logi_pro.infrastructure import repositories_sqlite as repo_mod

        db_mgr = None
        try:
            min_avail_val = float(min_available) if min_available is not None else None
            if min_avail_val is not None and min_avail_val < 0.0:
                raise ValueError("--min-available doit ?tre sup?rieur ou ?gal ? z?ro.")

            code_query = batch_code.strip().lower() if batch_code is not None and batch_code.strip() else None
            pid_filter = int(product_id) if product_id is not None else None
            sku_filter = sku.strip().lower() if sku is not None and sku.strip() else None
            zid_filter = int(zone_id) if zone_id is not None else None
            zcode_filter = zone_code.strip().lower() if zone_code is not None and zone_code.strip() else None
            wid_filter = int(warehouse_id) if warehouse_id is not None else None

            db_mgr = repo_mod.DatabaseManager(str(db_path))
            engine = db_mgr.get_engine()
            repo_mod.Base.metadata.create_all(bind=engine)
            session_maker = db_mgr.get_session_maker()

            norm_fn = getattr(repo_mod, "_normalize_utc", None)
            now_utc = datetime.now(timezone.utc)

            def _to_utc(dt_val: object) -> datetime | None:
                if dt_val is None:
                    return None
                if callable(norm_fn):
                    res = norm_fn(dt_val)
                    if isinstance(res, datetime):
                        return res if res.tzinfo is not None else res.replace(tzinfo=timezone.utc)
                if isinstance(dt_val, datetime):
                    return dt_val if dt_val.tzinfo is not None else dt_val.replace(tzinfo=timezone.utc)
                if isinstance(dt_val, str) and dt_val.strip():
                    parsed = datetime.fromisoformat(dt_val.strip())
                    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
                return None

            prod_orm = getattr(repo_mod, "ProductORM", None)
            with session_maker() as session:
                zone_rows = list(session.scalars(select(repo_mod.StorageZoneORM)).all())
                zones_by_id: dict[int, object] = {}
                for z_orm in zone_rows:
                    z_dom = repo_mod._zone_to_domain(z_orm) if hasattr(repo_mod, "_zone_to_domain") else z_orm
                    if getattr(z_dom, "id", None) is not None:
                        zones_by_id[int(z_dom.id)] = z_dom

                products_by_id: dict[int, object] = {}
                if prod_orm is not None:
                    for p in session.scalars(select(prod_orm)).all():
                        if getattr(p, "id", None) is not None:
                            products_by_id[int(p.id)] = p

                batch_rows = list(
                    session.scalars(select(repo_mod.StockBatchORM).order_by(repo_mod.StockBatchORM.id.asc())).all()
                )

            results: list[dict[str, object]] = []
            for b in batch_rows:
                b_id = int(b.id) if getattr(b, "id", None) is not None else None
                b_code_raw = str(getattr(b, "batch_code", "") or "")
                b_pid = int(b.product_id) if getattr(b, "product_id", None) is not None else None
                b_zid = int(b.zone_id) if getattr(b, "zone_id", None) is not None else None

                z_obj = zones_by_id.get(b_zid) if b_zid is not None else None
                b_wid = (
                    int(getattr(z_obj, "warehouse_id"))
                    if z_obj is not None and getattr(z_obj, "warehouse_id", None) is not None
                    else None
                )
                z_code_raw = str(getattr(z_obj, "code", "") or "") if z_obj is not None else ""

                p_obj = products_by_id.get(b_pid) if b_pid is not None else None
                p_sku_raw = str(getattr(p_obj, "sku", "") or "") if p_obj is not None else ""
                p_name_raw = str(getattr(p_obj, "name", "") or "") if p_obj is not None else ""
                p_type_raw = str(getattr(p_obj, "product_type", "") or "") if p_obj is not None else ""

                if code_query is not None and code_query not in b_code_raw.lower():
                    continue
                if pid_filter is not None and b_pid != pid_filter:
                    continue
                if sku_filter is not None and p_sku_raw.lower() != sku_filter:
                    continue
                if zid_filter is not None and b_zid != zid_filter:
                    continue
                if zcode_filter is not None and z_code_raw.lower() != zcode_filter:
                    continue
                if wid_filter is not None and b_wid != wid_filter:
                    continue

                exp_utc = _to_utc(getattr(b, "expires_at", None))
                is_expired = bool(exp_utc is not None and exp_utc <= now_utc)
                if exclude_expired and is_expired:
                    continue

                qty = round(float(getattr(b, "quantity", 0.0) or 0.0), 6)
                res_qty = round(float(getattr(b, "reserved_quantity", 0.0) or 0.0), 6)
                avail_qty = round(max(0.0, qty - res_qty), 6)

                if only_available and avail_qty <= 1e-9:
                    continue
                if only_reserved and res_qty <= 1e-9:
                    continue
                if min_avail_val is not None and (avail_qty + 1e-9) < min_avail_val:
                    continue

                results.append({
                    "batch_id": b_id,
                    "batch_code": b_code_raw,
                    "product_id": b_pid,
                    "product_sku": p_sku_raw or None,
                    "product_name": p_name_raw or None,
                    "product_type": p_type_raw or None,
                    "zone_id": b_zid,
                    "zone_code": z_code_raw or None,
                    "warehouse_id": b_wid,
                    "quantity": qty,
                    "reserved_quantity": res_qty,
                    "available_quantity": avail_qty,
                    "expired": is_expired,
                    "expires_at": exp_utc.isoformat() if exp_utc is not None else None,
                })

            tot_qty = round(sum(float(x["quantity"] or 0.0) for x in results), 6)
            tot_res = round(sum(float(x["reserved_quantity"] or 0.0) for x in results), 6)
            tot_avail = round(sum(float(x["available_quantity"] or 0.0) for x in results), 6)

            payload = {
                "batch_count": len(results),
                "total_quantity": tot_qty,
                "total_reserved_quantity": tot_res,
                "total_available_quantity": tot_avail,
                "batches": results,
            }

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                typer.echo(
                    f"Lots trouv?s ({len(results)}) : total={tot_qty}, "
                    f"r?serv?={tot_res}, disponible={tot_avail}."
                )
                for item in results:
                    typer.echo(
                        f"  - {item['batch_code']} (#{item['batch_id']}) | SKU={item['product_sku']} | "
                        f"Zone={item['zone_code']} | dispo={item['available_quantity']}/{item['quantity']}"
                    )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
        finally:
            if db_mgr is not None:
                try:
                    db_mgr.get_engine().dispose()
                except Exception:
                    pass

    @app.command("warehouse-summary")
    def warehouse_summary_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int | None = typer.Option(None, "--warehouse-id", help="Filtrer sur un identifiant d'entrep?t"),
        unit_price: float = typer.Option(0.0, "--unit-price", help="Prix unitaire par d?faut si absent du produit/lot"),
        currency: str = typer.Option("DZD", "--currency", help="Devise de valorisation ?conomique"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Produit une synth?se ?conomique et capacitaire par entrep?t."""
        import json
        from sqlalchemy import select
        from n_logi_pro.infrastructure import repositories_sqlite as repo_mod

        db_mgr = None
        try:
            wid_filter = int(warehouse_id) if warehouse_id is not None else None
            fallback_price = float(unit_price)
            if fallback_price < 0.0:
                raise ValueError("--unit-price doit ?tre sup?rieur ou ?gal ? z?ro.")
            clean_currency = currency.strip() if currency and currency.strip() else "DZD"

            db_mgr = repo_mod.DatabaseManager(str(db_path))
            engine = db_mgr.get_engine()
            repo_mod.Base.metadata.create_all(bind=engine)
            session_maker = db_mgr.get_session_maker()

            def _extract_unit_price(obj: object) -> float | None:
                if obj is None:
                    return None
                for attr in ("unit_price", "price", "unit_cost", "cost_per_unit", "price_per_unit"):
                    val = getattr(obj, attr, None)
                    if val is not None:
                        try:
                            fval = float(val)
                            if fval >= 0.0:
                                return fval
                        except (TypeError, ValueError):
                            pass
                return None

            prod_orm = getattr(repo_mod, "ProductORM", None)
            summaries: list[dict[str, object]] = []

            with session_maker() as session:
                wh_stmt = select(repo_mod.WarehouseORM).order_by(repo_mod.WarehouseORM.id.asc())
                if wid_filter is not None:
                    wh_stmt = wh_stmt.where(repo_mod.WarehouseORM.id == wid_filter)
                wh_rows = list(session.scalars(wh_stmt).all())

                if wid_filter is not None and not wh_rows:
                    raise ValueError(f"Entrep?t #{wid_filter} introuvable.")

                all_zones = list(
                    session.scalars(select(repo_mod.StorageZoneORM).order_by(repo_mod.StorageZoneORM.id.asc())).all()
                )
                all_batches = list(
                    session.scalars(select(repo_mod.StockBatchORM).order_by(repo_mod.StockBatchORM.id.asc())).all()
                )
                prods_by_id: dict[int, object] = {}
                if prod_orm is not None:
                    for p in session.scalars(select(prod_orm)).all():
                        if getattr(p, "id", None) is not None:
                            prods_by_id[int(p.id)] = p

                zones_by_wh: dict[int, list[dict[str, object]]] = {}
                zone_to_wh: dict[int, int] = {}
                for z_orm in all_zones:
                    z_dom = repo_mod._zone_to_domain(z_orm) if hasattr(repo_mod, "_zone_to_domain") else z_orm
                    z_id = int(getattr(z_dom, "id")) if getattr(z_dom, "id", None) is not None else None
                    z_wid = int(getattr(z_dom, "warehouse_id")) if getattr(z_dom, "warehouse_id", None) is not None else None
                    max_cap = round(float(getattr(z_dom, "max_capacity_kg", 0.0) or 0.0), 6)
                    if z_id is not None and z_wid is not None:
                        zone_to_wh[z_id] = z_wid
                        zones_by_wh.setdefault(z_wid, []).append({
                            "zone_id": z_id,
                            "code": str(getattr(z_dom, "code", "") or ""),
                            "max_capacity_kg": max_cap,
                            "load_kg": 0.0,
                        })

                wh_stats: dict[int, dict[str, float]] = {}
                for wh in wh_rows:
                    w_id = int(getattr(wh, "id"))
                    wh_stats[w_id] = {
                        "batch_count": 0.0,
                        "total_qty": 0.0,
                        "reserved_qty": 0.0,
                        "available_qty": 0.0,
                        "total_value": 0.0,
                        "reserved_value": 0.0,
                        "available_value": 0.0,
                    }

                for b in all_batches:
                    b_zid = int(getattr(b, "zone_id")) if getattr(b, "zone_id", None) is not None else None
                    if b_zid is None or b_zid not in zone_to_wh:
                        continue
                    b_wid = zone_to_wh[b_zid]
                    if b_wid not in wh_stats:
                        continue

                    qty = round(float(getattr(b, "quantity", 0.0) or 0.0), 6)
                    res_qty = round(float(getattr(b, "reserved_quantity", 0.0) or 0.0), 6)
                    avail_qty = round(max(0.0, qty - res_qty), 6)

                    b_pid = int(getattr(b, "product_id")) if getattr(b, "product_id", None) is not None else None
                    p_obj = prods_by_id.get(b_pid) if b_pid is not None else None
                    eff_price = _extract_unit_price(b)
                    if eff_price is None:
                        eff_price = _extract_unit_price(p_obj)
                    if eff_price is None:
                        eff_price = fallback_price

                    st_entry = wh_stats[b_wid]
                    st_entry["batch_count"] += 1.0
                    st_entry["total_qty"] = round(st_entry["total_qty"] + qty, 6)
                    st_entry["reserved_qty"] = round(st_entry["reserved_qty"] + res_qty, 6)
                    st_entry["available_qty"] = round(st_entry["available_qty"] + avail_qty, 6)
                    st_entry["total_value"] = round(st_entry["total_value"] + (qty * eff_price), 4)
                    st_entry["reserved_value"] = round(st_entry["reserved_value"] + (res_qty * eff_price), 4)
                    st_entry["available_value"] = round(st_entry["available_value"] + (avail_qty * eff_price), 4)

                    for z_item in zones_by_wh.get(b_wid, []):
                        if int(z_item["zone_id"]) == b_zid:
                            z_item["load_kg"] = round(float(z_item["load_kg"]) + qty, 6)
                            break

                for wh in wh_rows:
                    w_id = int(getattr(wh, "id"))
                    w_name = str(getattr(wh, "name", "") or "")
                    w_loc = getattr(wh, "location", None)
                    w_zones = zones_by_wh.get(w_id, [])
                    cap_total = round(sum(float(z["max_capacity_kg"]) for z in w_zones), 6)
                    load_total = round(sum(float(z["load_kg"]) for z in w_zones), 6)
                    rem_cap = round(cap_total - load_total, 6)
                    occ_pct = round((load_total / cap_total) * 100.0, 2) if cap_total > 0.0 else 0.0
                    s_val = wh_stats[w_id]

                    summaries.append({
                        "warehouse_id": w_id,
                        "name": w_name,
                        "location": w_loc,
                        "currency": clean_currency,
                        "zone_count": len(w_zones),
                        "batch_count": int(s_val["batch_count"]),
                        "capacity": {
                            "total_capacity_kg": cap_total,
                            "current_load_kg": load_total,
                            "remaining_capacity_kg": rem_cap,
                            "occupancy_pct": occ_pct,
                        },
                        "stock": {
                            "total_quantity": s_val["total_qty"],
                            "reserved_quantity": s_val["reserved_qty"],
                            "available_quantity": s_val["available_qty"],
                        },
                        "economics": {
                            "currency": clean_currency,
                            "total_value": s_val["total_value"],
                            "reserved_value": s_val["reserved_value"],
                            "available_value": s_val["available_value"],
                        },
                    })

            payload = {
                "warehouse_id": wid_filter,
                "currency": clean_currency,
                "warehouse_count": len(summaries),
                "warehouses": summaries,
            }

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                for item in summaries:
                    cap = item["capacity"]  # type: ignore[index]
                    eco = item["economics"]  # type: ignore[index]
                    typer.echo(
                        f"Entrep?t {item['name']} (#{item['warehouse_id']}) | "
                        f"Charge={cap['current_load_kg']}/{cap['total_capacity_kg']} kg ({cap['occupancy_pct']}%) | "
                        f"Valeur={eco['total_value']} {eco['currency']}"
                    )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
        finally:
            if db_mgr is not None:
                try:
                    db_mgr.get_engine().dispose()
                except Exception:
                    pass

    @app.command("transfer-batch-zone")
    def transfer_batch_zone_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        batch_id: int | None = typer.Option(None, "--batch-id", help="Identifiant du lot source"),
        batch_code: str | None = typer.Option(None, "--batch-code", help="Code du lot source"),
        target_zone_id: int | None = typer.Option(None, "--target-zone-id", help="Identifiant de la zone cible"),
        target_zone_code: str | None = typer.Option(None, "--target-zone-code", help="Code de la zone cible"),
        quantity: float | None = typer.Option(None, "--quantity", help="Quantit? ? transf?rer (d?faut: tout le lot)"),
        reason: str = typer.Option("zone-transfer", "--reason", help="Motif du transfert pour tra?abilit?"),
        dry_run: bool = typer.Option(False, "--dry-run", help="Simuler le transfert sans modifier la base"),
        as_json: bool = typer.Option(False, "--json", help="Afficher le r?sultat au format JSON"),
    ) -> None:
        """Transf?re tout ou partie d'un lot vers une autre zone compatible."""
        import inspect
        import json
        from datetime import datetime, timezone
        from sqlalchemy import select
        from n_logi_pro.infrastructure import repositories_sqlite as repo_mod

        db_mgr = None
        try:
            if batch_id is None and (batch_code is None or not batch_code.strip()):
                raise ValueError("Sp?cifiez --batch-id ou --batch-code.")
            if target_zone_id is None and (target_zone_code is None or not target_zone_code.strip()):
                raise ValueError("Sp?cifiez --target-zone-id ou --target-zone-code.")
            if quantity is not None and float(quantity) <= 0.0:
                raise ValueError("--quantity doit ?tre strictement positif.")

            clean_reason = reason.strip() if reason and reason.strip() else "zone-transfer"
            db_mgr = repo_mod.DatabaseManager(str(db_path))
            engine = db_mgr.get_engine()
            repo_mod.Base.metadata.create_all(bind=engine)
            session_maker = db_mgr.get_session_maker()

            prod_orm = getattr(repo_mod, "ProductORM", None)
            mv_orm = getattr(repo_mod, "StockMovementORM", None)
            if mv_orm is None:
                for attr_name in dir(repo_mod):
                    if "MovementORM" in attr_name:
                        mv_orm = getattr(repo_mod, attr_name)
                        break

            with session_maker() as session:
                all_batches = list(session.scalars(select(repo_mod.StockBatchORM)).all())
                src_batch = None
                for b in all_batches:
                    if batch_id is not None and getattr(b, "id", None) is not None and int(getattr(b, "id")) == int(batch_id):
                        src_batch = b
                        break
                    if (
                        batch_code is not None
                        and batch_code.strip()
                        and str(getattr(b, "batch_code", "") or "").strip().lower() == batch_code.strip().lower()
                    ):
                        src_batch = b
                        break

                if src_batch is None:
                    raise ValueError("Lot source introuvable.")

                src_bid = int(getattr(src_batch, "id")) if getattr(src_batch, "id", None) is not None else None
                src_bcode = str(getattr(src_batch, "batch_code", "") or "")
                src_pid = int(getattr(src_batch, "product_id")) if getattr(src_batch, "product_id", None) is not None else None
                src_zid = int(getattr(src_batch, "zone_id")) if getattr(src_batch, "zone_id", None) is not None else None

                all_zones = list(session.scalars(select(repo_mod.StorageZoneORM)).all())
                target_z_orm = None
                target_z_dom = None
                for z_orm in all_zones:
                    z_dom = repo_mod._zone_to_domain(z_orm) if hasattr(repo_mod, "_zone_to_domain") else z_orm
                    z_id_val = getattr(z_dom, "id", None)
                    z_code_val = str(getattr(z_dom, "code", "") or "").strip().lower()
                    if target_zone_id is not None and z_id_val is not None and int(z_id_val) == int(target_zone_id):
                        target_z_orm = z_orm
                        target_z_dom = z_dom
                        break
                    if target_zone_code is not None and target_zone_code.strip() and z_code_val == target_zone_code.strip().lower():
                        target_z_orm = z_orm
                        target_z_dom = z_dom
                        break

                if target_z_orm is None or target_z_dom is None:
                    raise ValueError("Zone cible introuvable.")

                dst_zid = int(getattr(target_z_dom, "id"))
                dst_zcode = str(getattr(target_z_dom, "code", "") or "")
                if src_zid is not None and int(src_zid) == dst_zid:
                    raise ValueError("La zone cible doit ?tre diff?rente de la zone source.")

                p_obj = session.get(prod_orm, int(src_pid)) if (prod_orm is not None and src_pid is not None) else None
                p_type = str(getattr(p_obj, "product_type", "") or "").strip().lower() if p_obj is not None else ""
                compat_raw = getattr(target_z_dom, "compatible_product_types", None)
                if compat_raw is None:
                    compat_raw = getattr(target_z_dom, "allowed_product_types", None)
                if compat_raw and p_type:
                    allowed_types = {str(t).strip().lower() for t in compat_raw if str(t).strip()}
                    if allowed_types and p_type not in allowed_types:
                        raise ValueError(
                            f"Type de produit '{p_type}' incompatible avec la zone cible '{dst_zcode}'."
                        )

                src_qty = round(float(getattr(src_batch, "quantity", 0.0) or 0.0), 6)
                src_res = round(float(getattr(src_batch, "reserved_quantity", 0.0) or 0.0), 6)
                avail_qty = round(max(0.0, src_qty - src_res), 6)

                xfer_qty = round(float(quantity), 6) if quantity is not None else avail_qty
                if xfer_qty <= 1e-9:
                    raise ValueError("Quantit? ? transf?rer invalide ou nulle.")
                if xfer_qty > (avail_qty + 1e-9):
                    raise ValueError(
                        f"Quantit? demand?e ({xfer_qty}) sup?rieure ? la quantit? disponible ({avail_qty})."
                    )

                is_full_transfer = abs(xfer_qty - src_qty) <= 1e-9 and src_res <= 1e-9
                max_cap = float(getattr(target_z_dom, "max_capacity_kg", 0.0) or 0.0)
                if max_cap > 0.0:
                    dst_batches = list(
                        session.scalars(
                            select(repo_mod.StockBatchORM).where(repo_mod.StockBatchORM.zone_id == dst_zid)
                        ).all()
                    )
                    dst_load = sum(float(getattr(db, "quantity", 0.0) or 0.0) for db in dst_batches)
                    if (dst_load + xfer_qty) > (max_cap + 1e-9):
                        raise ValueError(
                            f"Capacit? de la zone cible '{dst_zcode}' d?pass?e ({dst_load + xfer_qty:.2f} > {max_cap:.2f} kg)."
                        )

                src_new_qty = round(src_qty - xfer_qty, 6)
                dst_batch_id: int | None = None
                movement_recorded = False
                now_utc = datetime.now(timezone.utc)

                if not dry_run:
                    if is_full_transfer:
                        src_batch.zone_id = dst_zid
                        dst_batch_id = src_bid
                        src_new_qty = src_qty
                    else:
                        src_batch.quantity = src_new_qty
                        existing_dst = None
                        for b in all_batches:
                            if (
                                getattr(b, "id", None) != src_bid
                                and getattr(b, "zone_id", None) == dst_zid
                                and getattr(b, "product_id", None) == src_pid
                                and str(getattr(b, "batch_code", "") or "") == src_bcode
                            ):
                                existing_dst = b
                                break
                        if existing_dst is not None:
                            existing_dst.quantity = round(
                                float(getattr(existing_dst, "quantity", 0.0) or 0.0) + xfer_qty, 6
                            )
                            dst_batch_id = int(getattr(existing_dst, "id")) if getattr(existing_dst, "id", None) is not None else None
                        else:
                            new_batch = repo_mod.StockBatchORM(
                                product_id=src_pid,
                                zone_id=dst_zid,
                                batch_code=src_bcode,
                                quantity=xfer_qty,
                                reserved_quantity=0.0,
                                expires_at=getattr(src_batch, "expires_at", None),
                            )
                            session.add(new_batch)
                            session.flush()
                            dst_batch_id = int(getattr(new_batch, "id")) if getattr(new_batch, "id", None) is not None else None

                    if mv_orm is not None:
                        cols = getattr(getattr(mv_orm, "__table__", None), "columns", None)
                        col_names = set(cols.keys()) if cols is not None else set(inspect.signature(mv_orm).parameters.keys())
                        mv_kwargs: dict[str, object] = {}
                        if "batch_id" in col_names and src_bid is not None:
                            mv_kwargs["batch_id"] = dst_batch_id if is_full_transfer and dst_batch_id is not None else src_bid
                        if "movement_type" in col_names:
                            mv_kwargs["movement_type"] = "transfer"
                        elif "type" in col_names:
                            mv_kwargs["type"] = "transfer"
                        if "quantity" in col_names:
                            mv_kwargs["quantity"] = xfer_qty
                        if "source_zone_id" in col_names and src_zid is not None:
                            mv_kwargs["source_zone_id"] = src_zid
                        if "target_zone_id" in col_names:
                            mv_kwargs["target_zone_id"] = dst_zid
                        if "reason" in col_names:
                            mv_kwargs["reason"] = clean_reason
                        elif "note" in col_names:
                            mv_kwargs["note"] = clean_reason
                        if "created_at" in col_names:
                            mv_kwargs["created_at"] = now_utc
                        elif "timestamp" in col_names:
                            mv_kwargs["timestamp"] = now_utc
                        session.add(mv_orm(**mv_kwargs))
                        movement_recorded = True

                    session.commit()

            payload = {
                "dry_run": bool(dry_run),
                "batch_id": src_bid,
                "batch_code": src_bcode,
                "source_zone_id": src_zid,
                "target_zone_id": dst_zid,
                "target_zone_code": dst_zcode,
                "transferred_quantity": xfer_qty,
                "source_remaining_quantity": src_new_qty if not dry_run else src_qty,
                "destination_batch_id": dst_batch_id,
                "reason": clean_reason,
                "movement_recorded": movement_recorded,
            }

            if as_json:
                typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                mode_lbl = " (dry-run)" if dry_run else ""
                typer.echo(
                    f"Transfert lot {src_bcode} (#{src_bid}){mode_lbl} : "
                    f"{xfer_qty} vers zone {dst_zcode} (#{dst_zid})."
                )
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
        finally:
            if db_mgr is not None:
                try:
                    db_mgr.get_engine().dispose()
                except Exception:
                    pass

    @app.command("stock-valuation-report")
    def stock_valuation_report_cmd(
        db_path: Path = typer.Option(..., "--db", help="Chemin de la base SQLite"),
        warehouse_id: int | None = typer.Option(None, "--warehouse-id", help="Filtrer par entrepot"),
        unit_price: float = typer.Option(100.0, "--unit-price", help="Prix unitaire par defaut"),
        currency: str = typer.Option("DZD", "--currency", help="Devise du rapport"),
        output_path: Path | None = typer.Option(None, "--output", help="Fichier de sortie optionnel"),
        as_json: bool = typer.Option(False, "--json", help="Sortie JSON"),
    ) -> None:
        import json
        from sqlalchemy import select
        from n_logi_pro.infrastructure import repositories_sqlite as repo_mod

        db_mgr = None
        try:
            if float(unit_price) < 0.0:
                raise ValueError("--unit-price doit etre positif ou nul.")
            clean_currency = currency.strip() if currency and currency.strip() else "DZD"
            wid_filter = int(warehouse_id) if warehouse_id is not None else None

            db_mgr = repo_mod.DatabaseManager(str(db_path))
            engine = db_mgr.get_engine()
            repo_mod.Base.metadata.create_all(bind=engine)
            session_maker = db_mgr.get_session_maker()

            prod_orm = getattr(repo_mod, "ProductORM", None)
            rows_out: list[dict[str, object]] = []

            with session_maker() as session:
                zones = list(session.scalars(select(repo_mod.StorageZoneORM)).all())
                zone_wh: dict[int, int] = {}
                for z_orm in zones:
                    z_dom = repo_mod._zone_to_domain(z_orm) if hasattr(repo_mod, "_zone_to_domain") else z_orm
                    zid = getattr(z_dom, "id", None)
                    wid = getattr(z_dom, "warehouse_id", None)
                    if zid is not None and wid is not None:
                        zone_wh[int(zid)] = int(wid)

                prods: dict[int, object] = {}
                if prod_orm is not None:
                    for p in session.scalars(select(prod_orm)).all():
                        if getattr(p, "id", None) is not None:
                            prods[int(p.id)] = p

                batches = list(session.scalars(select(repo_mod.StockBatchORM).order_by(repo_mod.StockBatchORM.id.asc())).all())
                for b in batches:
                    zid = getattr(b, "zone_id", None)
                    wid = zone_wh.get(int(zid)) if zid is not None else None
                    if wid_filter is not None and wid != wid_filter:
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
                    rows_out.append({
                        "batch_id": getattr(b, "id", None),
                        "batch_code": str(getattr(b, "batch_code", "") or ""),
                        "warehouse_id": wid,
                        "zone_id": int(zid) if zid is not None else None,
                        "product_id": int(pid) if pid is not None else None,
                        "sku": getattr(p_obj, "sku", None) if p_obj is not None else None,
                        "quantity": qty,
                        "reserved_quantity": res,
                        "available_quantity": avail,
                        "unit_price": round(price, 4),
                        "total_value": round(qty * price, 4),
                        "available_value": round(avail * price, 4),
                    })

            total_val = round(sum(float(r["total_value"]) for r in rows_out), 4)
            avail_val = round(sum(float(r["available_value"]) for r in rows_out), 4)
            payload = {
                "warehouse_id": wid_filter,
                "currency": clean_currency,
                "batch_count": len(rows_out),
                "total_value": total_val,
                "available_value": avail_val,
                "batches": rows_out,
            }

            rendered = json.dumps(payload, ensure_ascii=False, indent=2) if as_json else (
                f"Valorisation stock ({len(rows_out)} lots) : total={total_val} {clean_currency}, "
                f"disponible={avail_val} {clean_currency}"
            )

            if output_path is not None:
                Path(output_path).parent.mkdir(parents=True, exist_ok=True)
                Path(output_path).write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

            typer.echo(rendered)
        except Exception as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(code=1) from exc
        finally:
            if db_mgr is not None:
                try:
                    db_mgr.get_engine().dispose()
                except Exception:
                    pass
