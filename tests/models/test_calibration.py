import numpy as np
import pytest

from botapuestas.models.calibration import Calibrator, calibrate_group

N = 20_000


def _log_loss(p, y):
    p = np.clip(p, 1e-9, 1 - 1e-9)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def _calibrated_data(seed=0):
    rng = np.random.default_rng(seed)
    p = rng.uniform(0.05, 0.95, N)
    return p, (rng.uniform(size=N) < p).astype(float)


def _overconfident_data(seed=1):
    rng = np.random.default_rng(seed)
    p = rng.uniform(0.05, 0.95, N)
    p_true = 0.5 + 0.5 * (p - 0.5)
    return p, (rng.uniform(size=N) < p_true).astype(float)


@pytest.mark.parametrize("method", ["platt", "isotonic"])
def test_well_calibrated_data_is_nearly_unchanged(method):
    p, y = _calibrated_data()
    cal = Calibrator(method).fit(p, y)
    assert np.abs(cal.transform(p) - p).mean() < 0.03


@pytest.mark.parametrize("method", ["platt", "isotonic"])
def test_overconfident_data_improves_log_loss(method):
    p, y = _overconfident_data()
    cal = Calibrator(method).fit(p, y)
    assert _log_loss(cal.transform(p), y) < _log_loss(p, y)


def test_none_is_identity():
    p, y = _calibrated_data()
    cal = Calibrator("none").fit(p, y)
    assert cal.transform(p) == pytest.approx(p)


@pytest.mark.parametrize("method", ["none", "platt", "isotonic"])
def test_output_strictly_inside_unit_interval(method):
    p, y = _overconfident_data()
    cal = Calibrator(method).fit(p, y)
    out = cal.transform(np.array([0.0, 1e-6, 0.5, 1 - 1e-6, 1.0]))
    assert out.min() >= 0.001 and out.max() <= 0.999


@pytest.mark.parametrize("method", ["platt", "isotonic"])
def test_transform_before_fit_raises(method):
    with pytest.raises(RuntimeError):
        Calibrator(method).transform(np.array([0.5]))


def test_unknown_method_raises():
    with pytest.raises(ValueError):
        Calibrator("bogus")  # type: ignore[arg-type]


def test_calibrate_group_rows_sum_to_one():
    rng = np.random.default_rng(2)
    raw = rng.dirichlet([2, 2, 2], size=N)
    outcomes = np.array([rng.choice(3, p=r) for r in raw[:2000]])
    cals = [
        Calibrator("platt").fit(raw[:2000, j], (outcomes == j).astype(float))
        for j in range(3)
    ]
    out = calibrate_group(raw, cals)
    assert out.shape == raw.shape
    assert out.sum(axis=1) == pytest.approx(np.ones(N))
    assert out.min() > 0


def test_calibrate_group_column_mismatch_raises():
    with pytest.raises(ValueError):
        calibrate_group(np.full((4, 3), 1 / 3), [Calibrator("none")])
