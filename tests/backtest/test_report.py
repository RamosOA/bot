from datetime import UTC, datetime

import pandas as pd

from botapuestas.backtest.params import ModelParams
from botapuestas.backtest.report import render_report


def test_render_report():
    summary = pd.DataFrame(
        [
            {
                "competition_code": "EPL",
                "market_family": "1x2",
                "n": 120,
                "hit_rate": 0.425,
                "roi_flat": 0.0512,
                "roi_kelly": 0.04,
                "final_bankroll": 1_234_567.8,
                "clv_mean": 0.012,
                "clv_lo": -0.01,
                "clv_hi": 0.03,
                "ll_model": 0.98,
                "ll_market": 0.97,
                "status": "en_prueba",
            }
        ]
    )
    params = ModelParams(xi=0.002, alpha_goals=0.7, blend_w=0.6, calibration="platt")
    md = render_report(summary, params, datetime(2026, 12, 1, 10, 0, tzinfo=UTC))
    assert "| EPL |" in md
    assert "xi" in md
    assert "ROI calculado con cuota media del mercado como proxy de BetPlay" in md
    assert "5.1 %" in md
    assert "1234568" in md.replace(".", "").replace(",", "").replace(" ", "")
