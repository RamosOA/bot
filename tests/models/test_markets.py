import math

import numpy as np
import pytest
from scipy.stats import poisson

from botapuestas.models.markets import Outcome, markets_from_lambdas

LH, LA = 1.5, 1.0


def _pmf_grid(lh: float, la: float, n: int = 16) -> np.ndarray:
    return np.outer(poisson.pmf(np.arange(n), lh), poisson.pmf(np.arange(n), la))


@pytest.fixture
def m():
    return markets_from_lambdas(LH, LA, 0.0)


def test_outcome_defaults():
    assert Outcome(0.4) == Outcome(win=0.4, push=0.0)


def test_all_keys_present(m):
    expected = {
        "1x2:home", "1x2:draw", "1x2:away", "dc:1x", "dc:12", "dc:x2",
        "dnb:home", "dnb:away", "btts:yes", "btts:no",
    }
    expected |= {f"ou:{x:.1f}:{s}" for x in (1.5, 2.5, 3.5) for s in ("over", "under")}
    expected |= {f"ah:{x:+.1f}:{s}" for x in (-1.5, -0.5, 0.5, 1.5) for s in ("home", "away")}
    assert set(m) == expected


def test_btts_closed_form(m):
    assert m["btts:yes"].win == pytest.approx((1 - math.exp(-1.5)) * (1 - math.exp(-1.0)), abs=1e-6)
    assert m["btts:yes"].win + m["btts:no"].win == pytest.approx(1.0)


def test_1x2_against_scipy(m):
    g = _pmf_grid(LH, LA)
    i, j = np.indices(g.shape)
    assert m["1x2:home"].win == pytest.approx(g[i > j].sum(), abs=1e-6)
    assert m["1x2:draw"].win == pytest.approx(g[i == j].sum(), abs=1e-6)
    assert m["1x2:away"].win == pytest.approx(g[i < j].sum(), abs=1e-6)
    total = sum(m[k].win for k in ("1x2:home", "1x2:draw", "1x2:away"))
    assert total == pytest.approx(1.0)


def test_double_chance_and_dnb(m):
    h, d, a = (m[f"1x2:{k}"].win for k in ("home", "draw", "away"))
    assert m["dc:1x"].win == pytest.approx(h + d)
    assert m["dc:12"].win == pytest.approx(h + a)
    assert m["dc:x2"].win == pytest.approx(d + a)
    assert m["dnb:home"].push == pytest.approx(d)
    assert m["dnb:away"].push == pytest.approx(d)
    assert m["dnb:home"].win == pytest.approx(h)
    assert m["dnb:away"].win == pytest.approx(a)


def test_over_under(m):
    g = _pmf_grid(LH, LA)
    s = np.add.outer(np.arange(16), np.arange(16))
    for line in (1.5, 2.5, 3.5):
        over = m[f"ou:{line:.1f}:over"]
        assert over.win == pytest.approx(g[s > line].sum(), abs=1e-6)
        assert over.push == 0.0
        assert over.win + m[f"ou:{line:.1f}:under"].win == pytest.approx(1.0)


def test_asian_handicap(m):
    g = _pmf_grid(LH, LA)
    gd = np.subtract.outer(np.arange(16), np.arange(16))
    assert m["ah:-0.5:home"].win == pytest.approx(m["1x2:home"].win)
    assert m["ah:+0.5:home"].win == pytest.approx(m["dc:1x"].win)
    assert m["ah:-1.5:home"].win == pytest.approx(g[gd >= 2].sum(), abs=1e-6)
    assert m["ah:+1.5:home"].win == pytest.approx(g[gd >= -1].sum(), abs=1e-6)
    for line in (-1.5, -0.5, 0.5, 1.5):
        home, away = m[f"ah:{line:+.1f}:home"], m[f"ah:{line:+.1f}:away"]
        assert home.push == away.push == 0.0
        assert home.win + away.win == pytest.approx(1.0)


def test_dixon_coles_rho_shifts_draw():
    base = markets_from_lambdas(LH, LA, 0.0)["1x2:draw"].win
    adj = markets_from_lambdas(LH, LA, -0.1)["1x2:draw"].win
    assert adj != pytest.approx(base)
    m = markets_from_lambdas(LH, LA, -0.1)
    assert sum(m[f"1x2:{k}"].win for k in ("home", "draw", "away")) == pytest.approx(1.0)


@pytest.mark.parametrize("lh,la", [(0.0, 1.0), (1.0, -0.5)])
def test_invalid_lambdas(lh, la):
    with pytest.raises(ValueError):
        markets_from_lambdas(lh, la, 0.0)
