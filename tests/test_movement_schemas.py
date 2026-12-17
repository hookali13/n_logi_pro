from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from n_logi_pro.domain.models import MovementType, StockMovement
from n_logi_pro.domain.schemas import (
    AdjustmentMovementCommand,
    InboundMovementCommand,
    OutboundMovementCommand,
    StockMovementRead,
    TransferMovementCommand,
)


class TestMovementSchemas:
    def test_valid_inbound_command(self) -> None:
        cmd = InboundMovementCommand(
            batch_id=1,
            quantity=50.0,
            target_zone_id=2,
            reason="  R?ception lot  ",
        )
        assert cmd.movement_type == MovementType.INBOUND
        assert cmd.quantity == 50.0
        assert cmd.reason == "R?ception lot"

    @pytest.mark.parametrize("bad_qty", [0.0, -10.0, float("inf")])
    def test_inbound_rejects_non_positive_or_infinite_quantity(self, bad_qty: float) -> None:
        with pytest.raises(ValidationError):
            InboundMovementCommand(batch_id=1, quantity=bad_qty)

    def test_outbound_rejects_extra_fields(self) -> None:
        with pytest.raises(ValidationError):
            OutboundMovementCommand(batch_id=1, quantity=10.0, unknown_field=123)

    def test_transfer_command_full_or_partial_quantity(self) -> None:
        full_transfer = TransferMovementCommand(batch_id=3, target_zone_id=5)
        assert full_transfer.quantity is None
        assert full_transfer.target_zone_id == 5

        partial_transfer = TransferMovementCommand(
            batch_id=3, target_zone_id=5, quantity=25.0, current_target_load_kg=10.0
        )
        assert partial_transfer.quantity == 25.0

    def test_adjustment_requires_non_zero_delta_and_reason(self) -> None:
        with pytest.raises(ValidationError):
            AdjustmentMovementCommand(batch_id=1, delta_quantity=0.0, reason="Nul")

        with pytest.raises(ValidationError):
            AdjustmentMovementCommand(batch_id=1, delta_quantity=-5.0, reason="   ")

        valid = AdjustmentMovementCommand(batch_id=1, delta_quantity=-5.0, reason="?cart comptage")
        assert valid.movement_type == MovementType.ADJUSTMENT
        assert valid.delta_quantity == -5.0

    def test_stock_movement_read_from_domain_model(self) -> None:
        now = datetime.now(timezone.utc)
        domain_mvt = StockMovement(
            id=10,
            batch_id=2,
            movement_type=MovementType.OUTBOUND,
            quantity=30.0,
            source_zone_id=1,
            reason="Exp?dition",
            created_at=now,
        )
        read_schema = StockMovementRead.model_validate(domain_mvt)
        assert read_schema.id == 10
        assert read_schema.movement_type == MovementType.OUTBOUND
        assert read_schema.quantity == 30.0
