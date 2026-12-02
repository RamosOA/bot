"""Model hyper-parameters shared by the walk-forward backtest and the tuner."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

CalibrationMethod = Literal["none", "platt", "isotonic"]


@dataclass(frozen=True)
class ModelParams:
    """``xi``: time-decay rate; ``alpha_goals``: weight of the goals model vs xG (1 = goals only);
    ``blend_w``: weight of the model vs the de-vigged market (1 = model only);
    ``calibration``: per-outcome calibrator fitted on the previous test season."""

    xi: float
    alpha_goals: float
    blend_w: float
    calibration: CalibrationMethod

    def __post_init__(self) -> None:
        if math.isnan(self.xi) or self.xi < 0:
            raise ValueError(f"xi must be >= 0, got {self.xi}")
        for name in ("alpha_goals", "blend_w"):
            value = getattr(self, name)
            if math.isnan(value) or not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be in [0, 1], got {value}")
        if self.calibration not in ("none", "platt", "isotonic"):
            raise ValueError(f"unknown calibration method: {self.calibration!r}")
