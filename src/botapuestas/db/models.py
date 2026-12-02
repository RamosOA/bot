from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from botapuestas.db.base import Base


class Team(Base):
    __tablename__ = "team"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)


class TeamAlias(Base):
    __tablename__ = "team_alias"
    __table_args__ = (UniqueConstraint("source", "alias", name="uq_team_alias_source_alias"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("team.id"))
    source: Mapped[str] = mapped_column(String)
    alias: Mapped[str] = mapped_column(String)


class Match(Base):
    __tablename__ = "match"
    __table_args__ = (
        UniqueConstraint(
            "competition_code",
            "season",
            "home_team_id",
            "away_team_id",
            "match_date",
            name="uq_match_identity",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    competition_code: Mapped[str] = mapped_column(String, index=True)
    season: Mapped[str] = mapped_column(String)
    kickoff_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    match_date: Mapped[date] = mapped_column(Date)  # UTC date of kickoff_utc
    home_team_id: Mapped[int] = mapped_column(ForeignKey("team.id"))
    away_team_id: Mapped[int] = mapped_column(ForeignKey("team.id"))
    home_goals: Mapped[int | None] = mapped_column(Integer)
    away_goals: Mapped[int | None] = mapped_column(Integer)
    home_xg: Mapped[float | None] = mapped_column(Float)
    away_xg: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String, default="scheduled")


class OddsSnapshot(Base):
    __tablename__ = "odds_snapshot"
    __table_args__ = (
        UniqueConstraint(
            "match_id",
            "bookmaker",
            "phase",
            "market",
            "selection",
            "line",
            name="uq_odds_snapshot",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("match.id"), index=True)
    bookmaker: Mapped[str] = mapped_column(String)
    phase: Mapped[str] = mapped_column(String)  # "pre" | "closing"
    market: Mapped[str] = mapped_column(String)
    selection: Mapped[str] = mapped_column(String)
    line: Mapped[float | None] = mapped_column(Float)
    odds: Mapped[float] = mapped_column(Float)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ModelRun(Base):
    __tablename__ = "model_run"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    kind: Mapped[str] = mapped_column(String)  # "tune" | "backtest"
    competition_code: Mapped[str] = mapped_column(String)
    params: Mapped[dict] = mapped_column(JSONB)
    metrics: Mapped[dict] = mapped_column(JSONB)
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
