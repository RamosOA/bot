"""Probability calibration (Platt scaling / isotonic regression)."""

from __future__ import annotations

from typing import Literal

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

CLIP_LOW = 0.001
CLIP_HIGH = 0.999
# Weak regularization so Platt does not shrink slopes toward 0.5 artificially.
_PLATT_C = 1e6


def _clip(p: np.ndarray) -> np.ndarray:
    return np.clip(np.asarray(p, dtype=float), CLIP_LOW, CLIP_HIGH)


def _logit(p: np.ndarray) -> np.ndarray:
    p = _clip(p)
    return np.log(p / (1.0 - p))


class Calibrator:
    """Binary probability calibrator.

    ``transform`` raises ``RuntimeError`` if called before ``fit`` for
    ``platt``/``isotonic``. Output is always clipped to [0.001, 0.999].
    """

    def __init__(self, method: Literal["none", "platt", "isotonic"]) -> None:
        if method not in ("none", "platt", "isotonic"):
            raise ValueError(f"unknown calibration method: {method!r}")
        self.method = method
        self._model: LogisticRegression | IsotonicRegression | None = None

    def fit(self, probs: np.ndarray, outcomes: np.ndarray) -> Calibrator:
        probs = np.asarray(probs, dtype=float)
        outcomes = np.asarray(outcomes).astype(int)
        if self.method == "platt":
            self._model = LogisticRegression(C=_PLATT_C, solver="lbfgs").fit(
                _logit(probs).reshape(-1, 1), outcomes
            )
        elif self.method == "isotonic":
            self._model = IsotonicRegression(out_of_bounds="clip").fit(
                _clip(probs), outcomes
            )
        return self

    def transform(self, probs: np.ndarray) -> np.ndarray:
        probs = np.asarray(probs, dtype=float)
        if self.method == "none":
            return _clip(probs)
        if self._model is None:
            raise RuntimeError("Calibrator must be fitted before transform")
        if self.method == "platt":
            out = self._model.predict_proba(_logit(probs).reshape(-1, 1))[:, 1]
        else:
            out = self._model.predict(_clip(probs))
        return _clip(out)


def calibrate_group(probs: np.ndarray, calibrators: list[Calibrator]) -> np.ndarray:
    """Apply one calibrator per column and renormalize each row to sum to 1."""
    probs = np.asarray(probs, dtype=float)
    if probs.ndim != 2 or probs.shape[1] != len(calibrators):
        raise ValueError("probs must be (n, k) with one calibrator per column")
    out = np.column_stack(
        [cal.transform(probs[:, j]) for j, cal in enumerate(calibrators)]
    )
    return out / out.sum(axis=1, keepdims=True)
