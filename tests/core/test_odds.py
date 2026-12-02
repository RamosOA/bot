import pytest

from botapuestas.core.odds import devig, expected_value, kelly_fraction, kelly_stake

METHODS = ["shin", "power", "multiplicative"]


@pytest.mark.parametrize("method", METHODS)
def test_devig_no_margin(method):
    assert devig([2.0, 2.0], method) == pytest.approx([0.5, 0.5], abs=1e-9)


@pytest.mark.parametrize("method", METHODS)
def test_devig_sums_to_one(method):
    assert sum(devig([1.5, 4.2, 7.0], method)) == pytest.approx(1.0)


def test_devig_shin_favourite_longshot_bias():
    odds = [1.5, 4.2, 7.0]
    assert devig(odds, "shin")[2] < devig(odds, "multiplicative")[2]


@pytest.mark.parametrize("bad", [[], [1.0, 3.0], [float("nan"), 2.0], [0.5, 3.0]])
def test_devig_invalid(bad):
    with pytest.raises(ValueError):
        devig(bad)


def test_devig_unknown_method():
    with pytest.raises(ValueError):
        devig([2.0, 3.0], "foo")  # type: ignore[arg-type]


def test_expected_value():
    assert expected_value(0.55, 2.0) == pytest.approx(0.10)
    assert expected_value(0.45, 2.0, push_prob=0.30) == pytest.approx(0.20)


@pytest.mark.parametrize(
    "args,kwargs",
    [((0.5, 0.9), {}), ((1.2, 2.0), {}), ((-0.1, 2.0), {}), ((0.7, 2.0), {"push_prob": 0.4}),
     ((0.5, float("nan")), {})],
)
def test_expected_value_invalid(args, kwargs):
    with pytest.raises(ValueError):
        expected_value(*args, **kwargs)


def test_kelly_fraction():
    assert kelly_fraction(0.55, 2.0) == pytest.approx(0.10)
    assert kelly_fraction(0.45, 2.0) == 0.0
    expected = (0.45 * 1 - 0.25) / (1 * 0.70)
    assert kelly_fraction(0.45, 2.0, push_prob=0.30) == pytest.approx(expected)


def test_kelly_stake():
    assert kelly_stake(0.55, 2.0, 1_000_000) == pytest.approx(20_000)
    assert kelly_stake(0.52, 2.0, 1_000_000) == pytest.approx(10_000)
    assert kelly_stake(0.40, 2.0, 1_000_000) == 0.0


def test_kelly_stake_invalid_bankroll():
    with pytest.raises(ValueError):
        kelly_stake(0.55, 2.0, -1)
