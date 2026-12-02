"""Búsqueda tolerante de equipos por nombre/alias."""

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib import resources

from rapidfuzz import fuzz, process

from botapuestas.core.names import normalize_name

ACCEPT_SCORE = 88.0
ACCEPT_MARGIN = 6.0
AMBIGUOUS_SCORE = 80.0
MIN_SCORE = 70.0


@dataclass
class MatchResult:
    canonical: str | None
    score: float
    candidates: list[str] = field(default_factory=list)

    @property
    def ambiguous(self) -> bool:
        return self.canonical is None and len(self.candidates) > 1


class TeamMatcher:
    """Resuelve nombres de equipos (de cualquier fuente) a su nombre canónico."""

    def __init__(self, aliases: dict[str, list[str]]):
        self.aliases = aliases
        # alias normalizado -> canónicos que lo reclaman
        self._index: dict[str, set[str]] = {}
        for canonical, names in aliases.items():
            for name in [canonical, *names]:
                key = normalize_name(name)
                if key:
                    self._index.setdefault(key, set()).add(canonical)

    @classmethod
    def from_seed(cls) -> "TeamMatcher":
        text = (
            resources.files("botapuestas.data")
            .joinpath("team_aliases.json")
            .read_text(encoding="utf-8")
        )
        return cls(json.loads(text))

    def match(self, query: str, restrict_to: Iterable[str] | None = None) -> MatchResult:
        key = normalize_name(query)
        if not key:
            return MatchResult(None, 0.0, [])
        allowed = set(restrict_to) if restrict_to is not None else None

        def visible(owners: set[str]) -> set[str]:
            return owners if allowed is None else owners & allowed

        exact = visible(self._index.get(key, set()))
        if len(exact) == 1:
            return MatchResult(next(iter(exact)), 100.0, list(exact))
        if len(exact) > 1:
            return MatchResult(None, 100.0, sorted(exact))

        choices = [k for k, owners in self._index.items() if visible(owners)]
        if not choices:
            return MatchResult(None, 0.0, [])
        best: dict[str, float] = {}
        for alias, score, _ in process.extract(
            key, choices, scorer=fuzz.WRatio, limit=None, score_cutoff=MIN_SCORE
        ):
            for canonical in visible(self._index[alias]):
                best[canonical] = max(best.get(canonical, 0.0), score)
        ranked = sorted(best.items(), key=lambda kv: (-kv[1], kv[0]))
        if not ranked:
            return MatchResult(None, 0.0, [])

        top_name, top_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0
        if top_score >= ACCEPT_SCORE and top_score - second_score >= ACCEPT_MARGIN:
            return MatchResult(top_name, top_score, [top_name])
        close = [name for name, score in ranked if score >= AMBIGUOUS_SCORE]
        if len(close) >= 2:
            return MatchResult(None, top_score, close)
        return MatchResult(None, top_score, [name for name, _ in ranked[:3]])
