import math

import pytest

from botapuestas.models.blend import combine_lambdas, log_pool


def test_log_pool_full_model_weight_returns_model():
    assert log_pool([0.6, 0.4], [0.4, 0.6], 1.0) == pytest.approx([0.6, 0.4])


def test_log_pool_zero_model_weight_returns_market():
    assert log_pool([0.6, 0.4], [0.4, 0.6], 0.0) == pytest.approx([0.4, 0.6])


def test_log_pool_equal_weight_of_symmetric_inputs_is_uniform():
    assert log_pool([0.6, 0.4], [0.4, 0.6], 0.5) == pytest.approx([0.5, 0.5])


def test_log_pool_three_outcomes_sums_to_one():
    result = log_pool([0.5, 0.3, 0.2], [0.45, 0.28, 0.27], 0.7)
    assert len(result) == 3
    assert sum(result) == pytest.approx(1.0)


def test_log_pool_returns_plain_floats():
    result = log_pool([0.5, 0.5], [0.4, 0.6], 0.3)
    assert all(type(p) is float for p in result)


def test_log_pool_rejects_non_positive_probability():
    with pytest.raises(ValueError):
        log_pool([0.6, 0.0], [0.4, 0.6], 0.5)
    with pytest.raises(ValueError):
        log_pool([0.6, 0.4], [-0.4, 1.4], 0.5)


@pytest.mark.parametrize("w", [-0.1, 1.1])
def test_log_pool_rejects_weight_outside_unit_interval(w):
    with pytest.raises(ValueError):
        log_pool([0.6, 0.4], [0.4, 0.6], w)


def test_log_pool_rejects_length_mismatch():
    with pytest.raises(ValueError):
        log_pool([0.6, 0.4], [0.3, 0.3, 0.4], 0.5)


def test_combine_lambdas_geometric_mean_of_home_goals():
    home, away = combine_lambdas((1.6, 1.0), (1.2, 1.0), 0.5)
    assert home == pytest.approx(math.sqrt(1.92))
    assert away == pytest.approx(1.0)


def test_combine_lambdas_without_xg_returns_goals():
    assert combine_lambdas((1.6, 1.0), None, 0.3) == (1.6, 1.0)


@pytest.mark.parametrize("alpha", [-0.1, 1.1])
def test_combine_lambdas_rejects_alpha_outside_unit_interval(alpha):
    with pytest.raises(ValueError):
        combine_lambdas((1.6, 1.0), (1.2, 1.0), alpha)


@pytest.mark.parametrize(
    "goals, xg",
    [((0.0, 1.0), (1.2, 1.0)), ((1.6, 1.0), (1.2, -0.5))],
)
def test_combine_lambdas_rejects_non_positive_lambda(goals, xg):
    with pytest.raises(ValueError):
        combine_lambdas(goals, xg, 0.5)
