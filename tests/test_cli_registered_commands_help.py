from __future__ import annotations

import typer
from typer.testing import CliRunner

from n_logi_pro.cli import app

runner = CliRunner()

EXPECTED_BUSINESS_COMMANDS: tuple[str, ...] = (
    "zone-stock",
    "transfer-batch",
    "audit-warehouse-integrity",
    "reconcile-warehouse",
    "list-warehouses",
    "list-movements",
    "release-expired-reservations",
    "purge-expired-batches",
    "product-stock",
    "export-warehouse-json",
    "reconcile-batches-from-movements",
    "check-zone-placement",
    "expiring-batches",
    "audit-reservations-capacity",
    "search-batches",
    "adjust-batch-quantity",
)


def _collect_command_paths(typer_app: typer.Typer, prefix: list[str] | None = None) -> list[list[str]]:
    base_prefix = list(prefix or [])
    paths: list[list[str]] = []
    seen: set[tuple[str, ...]] = set()

    for cmd in getattr(typer_app, "registered_commands", []):
        name = getattr(cmd, "name", None)
        if not name and getattr(cmd, "callback", None) is not None:
            name = getattr(cmd.callback, "__name__", "").replace("_", "-")
        if name:
            full_path = [*base_prefix, str(name)]
            key = tuple(full_path)
            if key not in seen:
                seen.add(key)
                paths.append(full_path)

    for grp in getattr(typer_app, "registered_groups", []):
        sub_typer = getattr(grp, "typer_instance", None)
        grp_name = getattr(grp, "name", None)
        sub_prefix = [*base_prefix, str(grp_name)] if grp_name else list(base_prefix)
        if isinstance(sub_typer, typer.Typer):
            for sub_path in _collect_command_paths(sub_typer, sub_prefix):
                key = tuple(sub_path)
                if key not in seen:
                    seen.add(key)
                    paths.append(sub_path)

    return paths


def test_all_business_cli_commands_registered() -> None:
    cmd_paths = _collect_command_paths(app)
    assert len(cmd_paths) > 0, "Aucune commande CLI enregistr?e sur l'application."

    registered_leaf_names = {p[-1] for p in cmd_paths}
    missing = [name for name in EXPECTED_BUSINESS_COMMANDS if name not in registered_leaf_names]
    assert not missing, f"Commandes CLI m?tier manquantes : {missing}"


def test_all_registered_cli_commands_respond_to_help() -> None:
    cmd_paths = _collect_command_paths(app)
    assert len(cmd_paths) > 0

    for cmd_path in cmd_paths:
        result = runner.invoke(app, [*cmd_path, "--help"])
        assert result.exit_code == 0, f"--help en ?chec pour {' '.join(cmd_path)} : {result.output}"
        assert len(result.output.strip()) > 0, f"Aide vide pour {' '.join(cmd_path)}"
