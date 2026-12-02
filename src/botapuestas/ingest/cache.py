"""Parquet cache for downloaded DataFrames."""

import time
from collections.abc import Callable
from datetime import timedelta

import pandas as pd

from botapuestas.config import get_settings


def cached(key: str, fetch: Callable[[], pd.DataFrame], max_age: timedelta) -> pd.DataFrame:
    """Return the cached parquet for ``key`` if younger than ``max_age``, else call ``fetch``."""
    path = get_settings().cache_dir / f"{key}.parquet"
    if path.exists() and time.time() - path.stat().st_mtime < max_age.total_seconds():
        return pd.read_parquet(path)
    df = fetch()
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path)
    return df
