"""One-off: download EPL 2023-2024 from football-data and record a 30-row test fixture.

Run once (``uv run python scripts/record_fixtures.py``); tests never touch the network.
``--synthetic`` builds a schema-faithful offline stand-in (deterministic fake odds) when
football-data is unreachable.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
OUT = FIXTURES / "fd_epl_2324_sample.parquet"
US_OUT = FIXTURES / "us_epl_2324_sample.parquet"

# football-data spelling -> Understat spelling.
US_NAMES = {
    "Man City": "Manchester City",
    "Man United": "Manchester United",
    "Nott'm Forest": "Nottingham Forest",
    "Newcastle": "Newcastle United",
    "Wolves": "Wolverhampton Wanderers",
    "Sheffield United": "Sheffield United",
}
UNMAPPED_ROW = 7  # this row's home team gets a name no alias/fuzzy match can resolve
UNMAPPED_NAME = "Xyzzyville Rangers"
SHIFTED_ROWS = (4, 12)  # Understat date 1 day off from football-data's (UTC)

# 2 forced NaN cells (row, column) to exercise the skip path.
NAN_CELLS = ((5, "psch"), (6, "avg_cd"))

TEAMS = [
    "Burnley", "Man City", "Arsenal", "Nott'm Forest", "Bournemouth", "West Ham", "Brighton",
    "Luton", "Everton", "Fulham", "Sheffield United", "Crystal Palace", "Newcastle",
    "Aston Villa", "Brentford", "Tottenham", "Chelsea", "Liverpool", "Wolves", "Man United",
]


def synthetic() -> pd.DataFrame:
    rng = np.random.default_rng(2324)
    rng_p = np.random.default_rng(2324 + 2)  # separate stream: keeps the other columns stable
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
        row["p>2.5"] = round(1.9 + rng_p.normal(0, 0.1), 2)
        row["p<2.5"] = round(1 / (1.03 - 1 / 1.9) + rng_p.normal(0, 0.05), 2)
        rows.append(row)
    return pd.DataFrame(rows)


def synthetic_understat(fd: pd.DataFrame) -> pd.DataFrame:
    """Understat-shaped (penaltyblog ``Understat.get_fixtures().reset_index()``) twin of ``fd``."""
    rng = np.random.default_rng(2324 + 1)
    rows = []
    for i, r in fd.iterrows():
        kickoff_utc = pd.Timestamp(r["datetime"]) - pd.Timedelta(hours=1)  # BST -> UTC
        if i in SHIFTED_ROWS:
            kickoff_utc += pd.Timedelta(days=1)
        home = US_NAMES.get(r["team_home"], r["team_home"])
        away = US_NAMES.get(r["team_away"], r["team_away"])
        if i == UNMAPPED_ROW:
            home = UNMAPPED_NAME
        fw = rng.dirichlet([3, 2, 3])
        rows.append(
            {
                "understat_id": str(20000 + i),
                "datetime": kickoff_utc,
                "team_home": home,
                "team_away": away,
                "goals_home": int(r["goals_home"]),
                "goals_away": int(r["goals_away"]),
                "xg_home": round(float(rng.uniform(0.2, 3.5)), 6),
                "xg_away": round(float(rng.uniform(0.2, 3.5)), 6),
                "forecast_w": float(fw[0]),
                "forecast_d": float(fw[1]),
                "forecast_l": float(fw[2]),
                "date": kickoff_utc.date(),
                "season": "2023-2024",
                "competition": "ENG Premier League",
            }
        )
    out = pd.DataFrame(rows)
    day = out["datetime"].dt.strftime("%Y-%m-%d")
    out["id"] = day + "---" + out["team_home"] + "---" + out["team_away"]
    return out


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

    if "--synthetic" in sys.argv:
        us = synthetic_understat(sample)
    else:
        from botapuestas.ingest.understat import fetch_us_season

        us_full = fetch_us_season("EPL", "2023-2024")
        print("US COLUMNS:", list(us_full.columns))
        us = us_full.head(30).reset_index(drop=True)
    us.to_parquet(US_OUT)
    print(f"wrote {US_OUT} ({len(us)} rows)")


if __name__ == "__main__":
    main()
