import numpy as np
import pytest

from botapuestas.backtest.metrics import brier, clv, log_loss, mean_ci, segment_status


def test_log_loss_uniform():
    assert log_loss([[0.5, 0.5]], [0]) == pytest.approx(0.693147, abs=1e-6)


def test_log_loss_perfect():
    assert log_loss([[1.0, 0.0]], [0]) == pytest.approx(0, abs=1e-12)


def test_log_loss_clips_zero_prob():
    assert np.isfinite(log_loss([[1.0, 0.0]], [1]))


def test_brier_worst_case():
    assert brier([[1, 0]], [1]) == 2.0


def test_shape_validation():
    with pytest.raises(ValueError):
        log_loss([[0.5, 0.5]], [0, 1])
    with pytest.raises(ValueError):
        brier([0.5, 0.5], [0])
    with pytest.raises(ValueError):
        log_loss([[0.5, 0.5]], [2])


def test_clv():
    assert clv(2.10, 0.5) == pytest.approx(0.05)


def test_clv_validation():
    with pytest.raises(ValueError):
        clv(1.0, 0.5)
    with pytest.raises(ValueError):
        clv(2.0, 0.0)
    with pytest.raises(ValueError):
        clv(2.0, 1.5)


def test_mean_ci_zero_variance():
    assert mean_ci([0.1] * 10) == (0.1, 0.1, 0.1)


def test_mean_ci_small_n():
    m, lo, hi = mean_ci([0.3])
    assert m == 0.3 and lo == -np.inf and hi == np.inf


def test_mean_ci_contains_mean():
    m, lo, hi = mean_ci([0.0, 1.0, 2.0, 3.0])
    assert lo < m < hi


def _clv(n: int, centre: float) -> list[float]:
    rng = np.random.default_rng(42)
    return (centre + rng.normal(0, 0.01, n)).tolist()


def test_en_prueba_below_min_bets():
    assert segment_status(149, [0.05] * 149, 0.98, 0.976) == "en_prueba"


def test_validado():
    assert segment_status(150, _clv(150, 0.05), 0.98, 0.976) == "validado"


def test_not_validado_if_model_worse_than_market():
    assert segment_status(150, _clv(150, 0.05), 0.982, 0.976) == "en_prueba"


def test_pausado():
    assert segment_status(100, _clv(100, -0.04), 0.98, 0.976) == "pausado"


def test_negative_below_min_bets_en_prueba():
    assert segment_status(99, _clv(99, -0.04), 0.98, 0.976) == "en_prueba"


def test_cap_backtest_status_needs_two_out_of_sample_seasons():
    from botapuestas.backtest.metrics import cap_backtest_status

    assert cap_backtest_status("validado", 1) == "en_prueba"
    assert cap_backtest_status("validado", 2) == "validado"
    assert cap_backtest_status("pausado", 1) == "pausado"
    assert cap_backtest_status("en_prueba", 3) == "en_prueba"
