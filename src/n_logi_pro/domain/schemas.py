"""Sch?mas Pydantic v2 de validation pour les mouvements de stock."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from n_logi_pro.domain.models import MovementType


class _BaseMovementCommand(BaseModel):
    """Base commune pour les commandes de mouvement de stock."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    batch_id: int = Field(..., gt=0, description="Identifiant du lot concern?")
    reason: str = Field(default="", max_length=255, description="Motif du mouvement")

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        return value.strip()


class InboundMovementCommand(_BaseMovementCommand):
    """Commande d'entr?e en stock (INBOUND)."""

    movement_type: Literal[MovementType.INBOUND] = MovementType.INBOUND
    quantity: float = Field(..., gt=0, description="Quantit? entrante strictement positive")
    target_zone_id: int | None = Field(default=None, gt=0, description="Zone cible optionnelle")
    current_zone_load_kg: float = Field(
        default=0.0, ge=0, description="Charge actuelle de la zone cible en kg"
    )

    @field_validator("quantity", "current_zone_load_kg")
    @classmethod
    def _finite_positive_floats(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("La valeur num?rique doit ?tre finie.")
        return value


class OutboundMovementCommand(_BaseMovementCommand):
    """Commande de sortie de stock (OUTBOUND)."""

    movement_type: Literal[MovementType.OUTBOUND] = MovementType.OUTBOUND
    quantity: float = Field(..., gt=0, description="Quantit? sortante strictement positive")

    @field_validator("quantity")
    @classmethod
    def _finite_outbound_quantity(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("La quantit? de sortie doit ?tre finie.")
        return value


class TransferMovementCommand(_BaseMovementCommand):
    """Commande de transfert de lot entre zones (TRANSFER)."""

    movement_type: Literal[MovementType.TRANSFER] = MovementType.TRANSFER
    target_zone_id: int = Field(..., gt=0, description="Identifiant de la zone cible")
    quantity: float | None = Field(
        default=None, gt=0, description="Quantit? ? transf?rer (None = totalit? du lot)"
    )
    current_target_load_kg: float = Field(
        default=0.0, ge=0, description="Charge actuelle de la zone cible en kg"
    )

    @field_validator("quantity", "current_target_load_kg")
    @classmethod
    def _finite_transfer_floats(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("La valeur num?rique doit ?tre finie.")
        return value

    @model_validator(mode="after")
    def _validate_transfer_zones(self) -> TransferMovementCommand:
        if self.target_zone_id <= 0:
            raise ValueError("La zone cible doit ?tre valide.")
        return self


class AdjustmentMovementCommand(_BaseMovementCommand):
    """Commande d'ajustement d'inventaire (ADJUSTMENT, positif ou n?gatif)."""

    movement_type: Literal[MovementType.ADJUSTMENT] = MovementType.ADJUSTMENT
    delta_quantity: float = Field(..., description="Variation de quantit? (non nulle)")
    reason: str = Field(..., min_length=1, max_length=255, description="Motif obligatoire")

    @field_validator("delta_quantity")
    @classmethod
    def _non_zero_finite_delta(cls, value: float) -> float:
        if not math.isfinite(value) or value == 0.0:
            raise ValueError("delta_quantity doit ?tre fini et diff?rent de z?ro.")
        return value

    @field_validator("reason")
    @classmethod
    def _required_reason(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Un motif non vide est requis pour un ajustement.")
        return cleaned


class StockMovementRead(BaseModel):
    """Repr?sentation de lecture s?rialisable d'un mouvement enregistr?."""

    model_config = ConfigDict(from_attributes=True)

    id: int | None
    batch_id: int
    movement_type: MovementType
    quantity: float
    source_zone_id: int | None = None
    target_zone_id: int | None = None
    reason: str = ""
    created_at: datetime
