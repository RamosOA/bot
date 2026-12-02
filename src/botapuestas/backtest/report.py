"""Markdown (Spanish) backtest report."""

from __future__ import annotations

import math
from datetime import datetime

import pandas as pd

from botapuestas.backtest.metrics import MIN_OOS_SEASONS_FOR_VALIDATION
from botapuestas.backtest.params import ModelParams

_HEADERS = [
    "Competición",
    "Mercado",
    "N apuestas",
    "Acierto",
    "ROI plano",
    "ROI Kelly",
    "Banca final",
    "CLV medio",
    "CLV IC90",
    "LL modelo",
    "LL mercado",
    "Sin mercado",
    "Estado",
]


def _pct(v: float) -> str:
    return "n/d" if v is None or not math.isfinite(v) else f"{v * 100:.1f} %"


def _cop(v: float) -> str:
    return "n/d" if v is None or math.isnan(v) else f"{v:,.0f} COP".replace(",", ".")


def _num(v: float) -> str:
    return "n/d" if v is None or math.isnan(v) else f"{v:.4f}"


def render_report(
    summary: pd.DataFrame,
    params: ModelParams,
    generated_at: datetime,
    calibration_applied: bool | None = None,
    oos_seasons: int | None = None,
) -> str:
    lines = [
        "# Informe de backtest",
        "",
        f"Generado: {generated_at.isoformat(timespec='seconds')}",
        "",
        "## Parámetros del modelo",
        "",
        f"- xi: {params.xi}",
        f"- alpha_goals: {params.alpha_goals}",
        f"- blend_w: {params.blend_w}",
        f"- calibración: {params.calibration}",
        *(
            []
            if calibration_applied is None
            else [f"- calibración aplicada: {'sí' if calibration_applied else 'no'}"]
        ),
        *([] if oos_seasons is None else [f"- temporadas fuera de muestra: {oos_seasons}"]),
        *(
            [
                f"- estado limitado a en_prueba: validar exige ≥ {MIN_OOS_SEASONS_FOR_VALIDATION} "
                "temporadas fuera de muestra (spec 8.1)"
            ]
            if oos_seasons is not None and oos_seasons < MIN_OOS_SEASONS_FOR_VALIDATION
            else []
        ),
        "",
        "## Resultados por segmento",
        "",
        "| " + " | ".join(_HEADERS) + " |",
        "|" + "|".join(["---"] * len(_HEADERS)) + "|",
    ]
    for r in summary.itertuples(index=False):
        cells = [
            str(r.competition_code),
            str(r.market_family),
            str(int(r.n)),
            _pct(r.hit_rate),
            _pct(r.roi_flat),
            _pct(r.roi_kelly),
            _cop(r.final_bankroll),
            _pct(r.clv_mean),
            f"[{_pct(r.clv_lo)}, {_pct(r.clv_hi)}]",
            _num(r.ll_model),
            _num(r.ll_market),
            str(int(getattr(r, "n_skipped_no_market", 0))),
            str(r.status),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    lines += ["", "> ROI calculado con cuota media del mercado como proxy de BetPlay.", ""]
    return "\n".join(lines)
