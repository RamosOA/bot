"""One-off: download EPL 2023-2024 from football-data and record a 30-row test fixture.

Run once (``uv run python scripts/record_fixtures.py``); tests never touch the network.
``--synthetic`` builds a schema-faithful offline stand-in (deterministic fake odds) when
football-data is unreachable.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "fd_epl_2324_sample.parquet"

# 2 forced NaN cells (row, column) to exercise the skip path.
NAN_CELLS = ((5, "psch"), (6, "avg_cd"))

TEAMS = [
    "Burnley", "Man City", "Arsenal", "Nott'm Forest", "Bournemouth", "West Ham", "Brighton",
    "Luton", "Everton", "Fulham", "Sheffield United", "Crystal Palace", "Newcastle",
    "Aston Villa", "Brentford", "Tottenham", "Chelsea", "Liverpool", "Wolves", "Man United",
]


def synthetic() -> pd.DataFrame:
    rng = np.random.default_rng(2324)
    rows = []
    for i in range(30):
        h, a = TEAMS[(2 * i) % 20], TEAMS[(2 * i + 1) % 20]
        dt = pd.Timestamp("2023-08-11 20:00") + pd.Timedelta(days=i // 3, hours=(i % 3) * 2)
        row = {
            "competition": "ENG Premier League",
            "season": "2023-2024",
            "datetime": dt,
            "date": dt.normalize(),
            "team_home": h,
            "team_away": a,
            "fthg": int(rng.integers(0, 4)),
            "ftag": int(rng.integers(0, 4)),
        }
        row["goals_home"], row["goals_away"] = row["fthg"], row["ftag"]
        p = rng.dirichlet([4, 2.5, 3.5]) * 1.03
        for col, prob in zip(("h", "d", "a"), p, strict=True):
            row["ps" + col] = round(1 / prob, 2)
            row["psc" + col] = round(1 / prob * 0.98, 2)
            row["avg_" + col] = round(1 / prob * 0.97, 2)
            row["avg_c" + col] = round(1 / prob * 0.96, 2)
            row["max_" + col] = round(1 / prob * 1.03, 2)
        for suffix, base in (("pc", 1.9), ("avg", 1.85), ("avg_c", 1.83)):
            row[f"{suffix}>2.5"] = round(base + rng.normal(0, 0.1), 2)
            row[f"{suffix}<2.5"] = round(1 / (1.03 - 1 / base) + rng.normal(0, 0.05), 2)
        rows.append(row)
    return pd.DataFrame(rows)


def main() -> None:
    if "--synthetic" in sys.argv:
        sample = synthetic()
    else:
        from botapuestas.ingest.footballdata import fetch_fd_season

        df = fetch_fd_season("EPL", "2023-2024")
        print("COLUMNS:", list(df.columns))
        sample = df.head(30).reset_index(drop=True)
    for row, col in NAN_CELLS:
        sample.loc[row, col] = np.nan
    OUT.parent.mkdir(parents=True, exist_ok=True)
    sample.to_parquet(OUT)
    print(f"wrote {OUT} ({len(sample)} rows)")
    print(sample.head(2).T)


if __name__ == "__main__":
    main()
