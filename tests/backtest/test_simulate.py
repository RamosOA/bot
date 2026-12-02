import math

import numpy as np
import pandas as pd
import pytest

from botapuestas.backtest.simulate import BetsResult, simulate_value_bets
from botapuestas.core.odds import kelly_stake


def _row(mid, day, key, p, odds, won, close=np.nan, skip=None, comp="EPL"):
    return {
        "match_id": mid,
        "competition_code": comp,
        "season": "2324",
        "kickoff_utc": pd.Timestamp(f"2024-01-{day:02d}", tz="UTC"),
        "market_key": key,
        "p_model": p,
        "p_market_open": p,
        "p_final": p,
        "won": won,
        "push": False,
        "odds_taken": odds,
        "odds_close_pin": np.nan,
        "p_close_fair": close,
        "skip_reason": skip,
    }


def _preds():
    return pd.DataFrame(
        [
            _row(1, 1, "1x2:home", 0.55, 2.0, True, close=0.53),
            _row(2, 2, "1x2:home", 0.50, 2.0, True),
            _row(3, 3, "1x2:home", 0.30, 4.0, False),
            _row(4, 4, "1x2:home", 0.60, np.nan, True),
        ]
    )


def test_hand_built_three_matches():
    res = simulate_value_bets(_preds())
    assert isinstance(res, BetsResult)
    bets = res.bets
    assert list(bets["match_id"]) == [1, 3]
    assert bets["stake"].iloc[0] == pytest.approx(20_000)
    assert bets["bankroll_after"].iloc[0] == pytest.approx(1_020_000)
    assert bets["stake"].iloc[1] == pytest.approx(kelly_stake(0.30, 4.0, 1_020_000))
    assert bets["profit"].iloc[1] == pytest.approx(-bets["stake"].iloc[1])
    assert bets["clv"].iloc[0] == pytest.approx(2.0 * 0.53 - 1)
    assert math.isnan(bets["clv"].iloc[1])
    row = res.summary.iloc[0]
    assert row["n"] == 2
    assert row["hit_rate"] == pytest.approx(0.5)
    assert row["roi_flat"] == pytest.approx(0.0)
    expected_final = 1_020_000 - kelly_stake(0.30, 4.0, 1_020_000)
    assert row["final_bankroll"] == pytest.approx(expected_final)
    assert row["roi_kelly"] == pytest.approx(
        (expected_final - 1_000_000) / (20_000 + kelly_stake(0.30, 4.0, 1_020_000))
    )
    assert row["status"] == "en_prueba"
    assert row["clv_mean"] == pytest.approx(0.06)


def test_one_selection_per_match_family_and_skip_rows():
    rows = [
        _row(1, 1, "1x2:home", 0.50, 2.2, False),
        _row(1, 1, "1x2:draw", 0.30, 3.0, False),
        _row(1, 1, "1x2:away", 0.20, 5.0, True),
        _row(2, 2, "1x2:home", 0.9, 2.0, True, skip="sin_historial"),
    ]
    bets = simulate_value_bets(pd.DataFrame(rows)).bets
    assert len(bets) == 1
    assert bets["market_key"].iloc[0] == "1x2:home"  # EV 0.10 vs 0.0 vs 0.0
    assert bets["market_family"].iloc[0] == "1x2"


def test_log_loss_over_complete_matches():
    rows = []
    for sel, p, close, won in [
        ("home", 0.5, 0.4, True),
        ("draw", 0.3, 0.3, False),
        ("away", 0.2, 0.3, False),
    ]:
        rows.append(_row(1, 1, f"1x2:{sel}", p, 1.5, won, close=close))
    # incomplete match (missing close for one selection) is excluded
    rows.append(_row(2, 2, "1x2:home", 0.5, 1.5, True, close=0.5))
    rows.append(_row(2, 2, "1x2:draw", 0.3, 1.5, False))
    rows.append(_row(2, 2, "1x2:away", 0.2, 1.5, False, close=0.3))
    s = simulate_value_bets(pd.DataFrame(rows)).summary.iloc[0]
    assert s["ll_model"] == pytest.approx(-math.log(0.5))
    assert s["ll_market"] == pytest.approx(-math.log(0.4))


def test_log_loss_nan_without_complete_matches():
    s = simulate_value_bets(_preds()).summary.iloc[0]
    assert math.isnan(s["ll_model"]) and math.isnan(s["ll_market"])
    assert s["status"] == "en_prueba"


def test_dirty_odds_and_probs_do_not_crash():
    rows = [
        _row(1, 1, "1x2:home", 0.60, 1.0, True),
        _row(2, 2, "1x2:home", 0.60, 0.0, True),
        _row(3, 3, "1x2:home", 1.20, 2.0, True),
        _row(4, 4, "1x2:home", 0.55, 2.0, True, close=0.0),
        _row(5, 5, "1x2:home", 0.55, 2.0, True, close=0.5),
    ]
    res = simulate_value_bets(pd.DataFrame(rows))
    assert list(res.bets["match_id"]) == [4, 5]
    assert math.isnan(res.bets["clv"].iloc[0])
    assert res.summary.iloc[0]["clv_mean"] == pytest.approx(0.0)


def _market_missing_preds():
    rows = [
        _row(1, 1, "1x2:home", 0.60, 2.0, True),  # no opening market, high apparent EV
        _row(1, 1, "1x2:draw", 0.20, 3.0, False),
        _row(2, 2, "1x2:home", 0.55, 2.0, True),  # with market
    ]
    df = pd.DataFrame(rows)
    df.loc[df["match_id"] == 1, "p_market_open"] = np.nan
    return df


def test_require_market_skips_rows_without_opening_market():
    res = simulate_value_bets(_market_missing_preds(), require_market=True)
    assert list(res.bets["match_id"]) == [2]
    assert res.summary.iloc[0]["n_skipped_no_market"] == 1  # once per match+family


def test_require_market_false_keeps_previous_behaviour():
    res = simulate_value_bets(_market_missing_preds(), require_market=False)
    assert list(res.bets["match_id"]) == [1, 2]
    assert res.summary.iloc[0]["n_skipped_no_market"] == 0


def test_require_market_is_default():
    res = simulate_value_bets(_market_missing_preds())
    assert list(res.bets["match_id"]) == [2]
