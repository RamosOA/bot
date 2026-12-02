import logging
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import requests

from botapuestas.ingest import pipeline

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


@pytest.fixture
def cache_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "botapuestas.ingest.cache.get_settings", lambda: SimpleNamespace(cache_dir=tmp_path)
    )
    return tmp_path


def _fetch_fd(comp, season):
    return pd.read_parquet(FIXTURES / "fd_epl_2324_sample.parquet")


def _broken_understat(comp, season):
    raise requests.exceptions.JSONDecodeError("Expecting value", "<html>", 0)


def test_understat_failure_keeps_football_data_and_is_recorded(db_session, cache_dir, caplog):
    with caplog.at_level(logging.WARNING):
        res = pipeline.ingest_season(
            db_session,
            "EPL",
            "2023-2024",
            throttle=pipeline.Throttle(lambda _: None),
            fetch_fd=_fetch_fd,
            fetch_us=_broken_understat,
        )
    assert res.fd.matches_upserted == 30
    assert res.xg.attached == 0
    assert res.xg_error is not None and "Expecting value" in res.xg_error
    assert "Understat no disponible para EPL 2023-2024" in caplog.text
    assert "se continúa sin xG" in caplog.text
    # The failure is not cached: the next run tries Understat again.
    assert not (cache_dir / "us_EPL_2023-2024.parquet").exists()


def test_understat_ok_has_no_xg_error(db_session, cache_dir):
    us = pd.read_parquet(FIXTURES / "us_epl_2324_sample.parquet")
    res = pipeline.ingest_season(
        db_session,
        "EPL",
        "2023-2024",
        throttle=pipeline.Throttle(lambda _: None),
        fetch_fd=_fetch_fd,
        fetch_us=lambda comp, season: us,
    )
    assert res.xg_error is None
    assert res.xg.attached > 0


def test_ingest_history_continues_after_understat_failure(db_session, cache_dir, monkeypatch):
    real = pipeline.ingest_season

    def season(session, comp, season, **kwargs):
        return real(session, comp, season, fetch_fd=_fetch_fd, fetch_us=_broken_understat, **kwargs)

    monkeypatch.setattr(pipeline, "ingest_season", season)
    results = pipeline.ingest_history(
        db_session, ["EPL"], ["2023-2024", "2024-2025"], sleep=lambda _: None
    )
    assert list(results) == ["EPL 2023-2024", "EPL 2024-2025"]
    assert all(r.xg_error for r in results.values())
    assert all(r.fd.matches_upserted == 30 for r in results.values())
