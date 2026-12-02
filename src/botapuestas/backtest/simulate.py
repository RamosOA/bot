"""Value-bet simulation over walk-forward predictions (spec 8)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from botapuestas.backtest.metrics import clv, log_loss, mean_ci, segment_status
from botapuestas.core.odds import expected_value, kelly_stake

_SELECTIONS = {"1x2": ("home", "draw", "away"), "ou:2.5": ("over", "under")}

_BET_COLUMNS = [
    "match_id",
    "competition_code",
    "season",
    "kickoff_utc",
    "market_key",
    "market_family",
    "p_final",
    "odds_taken",
    "ev",
    "stake",
    "won",
    "profit",
    "bankroll_after",
    "clv",
]
_SUMMARY_COLUMNS = [
    "competition_code",
    "market_family",
    "n",
    "hit_rate",
    "roi_flat",
    "roi_kelly",
    "final_bankroll",
    "clv_mean",
    "clv_lo",
    "clv_hi",
    "ll_model",
    "ll_market",
    "n_skipped_no_market",
    "status",
]


@dataclass
class BetsResult:
    bets: pd.DataFrame
    summary: pd.DataFrame


def _family(market_key: str) -> str:
    return market_key.rsplit(":", 1)[0]


def _log_losses(group: pd.DataFrame, family: str) -> tuple[float, float]:
    """Log-loss of p_final and p_close_fair over matches with every selection complete."""
    sels = _SELECTIONS.get(family)
    if sels is None:
        return float("nan"), float("nan")
    valid = group[group["skip_reason"].isna()]
    model_rows, market_rows, outcomes = [], [], []
    for _, m in valid.groupby("match_id"):
        by_sel = {r.market_key.rsplit(":", 1)[1]: r for r in m.itertuples()}
        if set(by_sel) != set(sels) or len(m) != len(sels):
            continue
        rows = [by_sel[s] for s in sels]
        pm = [r.p_final for r in rows]
        pc = [r.p_close_fair for r in rows]
        wins = [bool(r.won) for r in rows]
        if np.isnan(pm).any() or np.isnan(pc).any() or sum(wins) != 1:
            continue
        model_rows.append(pm)
        market_rows.append(pc)
        outcomes.append(wins.index(True))
    if not outcomes:
        return float("nan"), float("nan")
    return log_loss(model_rows, outcomes), log_loss(market_rows, outcomes)


def simulate_value_bets(
    preds: pd.DataFrame,
    threshold: float = 0.03,
    min_prob: float = 0.20,
    bankroll: float = 1_000_000,
    kelly_fraction: float = 0.25,
    cap_pct: float = 0.02,
    require_market: bool = True,
) -> BetsResult:
    """Simulate value betting on walk-forward predictions.

    A selection is bet when EV >= ``threshold`` and p_final >= ``min_prob``; at most one
    selection (highest EV) per match and market family. Bets are processed in
    chronological order (kickoff, match_id, market_key) and each is settled immediately,
    so the Kelly stake uses the bankroll left by all earlier bets. The bankroll is global
    across segments.

    With ``require_market`` rows without an opening market (``p_market_open`` NaN) are not
    eligible: their p_final is the model alone, which is only trustworthy when blend_w == 1.
    Such rows are counted per segment (once per match and family) in ``n_skipped_no_market``.
    """
    df = preds.copy()
    df["market_family"] = df["market_key"].map(_family)
    eligible = df[
        df["skip_reason"].isna()
        & (df["odds_taken"] > 1.0)
        & np.isfinite(df["odds_taken"].astype(float))
        & df["p_final"].between(0.0, 1.0)
    ]
    no_market = eligible["p_market_open"].isna()
    skipped = eligible[no_market] if require_market else eligible.iloc[0:0]
    skipped_counts = (
        skipped.drop_duplicates(["match_id", "market_family"])
        .groupby(["competition_code", "market_family"])
        .size()
    )
    if require_market:
        eligible = eligible[~no_market]

    candidates = []
    for row in eligible.itertuples(index=False):
        ev = expected_value(row.p_final, row.odds_taken)
        if ev >= threshold and row.p_final >= min_prob:
            candidates.append((row, ev))
    best: dict[tuple, tuple] = {}
    for row, ev in sorted(candidates, key=lambda c: (-c[1], c[0].market_key)):
        best.setdefault((row.match_id, row.market_family), (row, ev))
    chosen = sorted(best.values(), key=lambda c: (c[0].kickoff_utc, c[0].match_id, c[0].market_key))

    bank = float(bankroll)
    records = []
    for row, ev in chosen:
        stake = kelly_stake(
            row.p_final, row.odds_taken, bank, fraction=kelly_fraction, cap_pct=cap_pct
        )
        won = bool(row.won)
        profit = stake * (row.odds_taken - 1.0) if won else -stake
        bank += profit
        close = (
            clv(row.odds_taken, row.p_close_fair)
            if pd.notna(row.p_close_fair) and 0.0 < row.p_close_fair <= 1.0
            else float("nan")
        )
        records.append(
            {
                "match_id": row.match_id,
                "competition_code": row.competition_code,
                "season": row.season,
                "kickoff_utc": row.kickoff_utc,
                "market_key": row.market_key,
                "market_family": row.market_family,
                "p_final": row.p_final,
                "odds_taken": row.odds_taken,
                "ev": ev,
                "stake": stake,
                "won": won,
                "profit": profit,
                "bankroll_after": bank,
                "clv": close,
            }
        )
    bets = pd.DataFrame(records, columns=_BET_COLUMNS)

    summary_rows = []
    for (comp, fam), group in df.groupby(["competition_code", "market_family"], sort=True):
        seg = bets[(bets["competition_code"] == comp) & (bets["market_family"] == fam)]
        n = len(seg)
        ll_model, ll_market = _log_losses(group, fam)
        clvs = seg["clv"].dropna().to_numpy()
        if clvs.size:
            c_mean, c_lo, c_hi = mean_ci(clvs, level=0.9)
        else:
            c_mean = c_lo = c_hi = float("nan")
        final = float(bankroll + seg["profit"].sum())
        stakes = float(seg["stake"].sum())
        flat = np.where(seg["won"], seg["odds_taken"] - 1.0, -1.0)
        if np.isnan(ll_model) or np.isnan(ll_market) or clvs.size == 0:
            status = "en_prueba"
        else:
            status = segment_status(n, clvs, ll_model, ll_market)
        summary_rows.append(
            {
                "competition_code": comp,
                "market_family": fam,
                "n": n,
                "hit_rate": float(seg["won"].mean()) if n else float("nan"),
                # flat stake of 1 per bet
                "roi_flat": float(flat.sum() / n) if n else float("nan"),
                # (final - initial bankroll) / total staked, within the segment
                "roi_kelly": (final - bankroll) / stakes if stakes > 0 else float("nan"),
                "final_bankroll": final,
                "clv_mean": c_mean,
                "clv_lo": c_lo,
                "clv_hi": c_hi,
                "ll_model": ll_model,
                "ll_market": ll_market,
                "n_skipped_no_market": int(skipped_counts.get((comp, fam), 0)),
                "status": status,
            }
        )
    return BetsResult(bets=bets, summary=pd.DataFrame(summary_rows, columns=_SUMMARY_COLUMNS))
