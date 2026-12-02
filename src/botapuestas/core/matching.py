"""Búsqueda tolerante de equipos por nombre/alias."""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib import resources

from rapidfuzz import fuzz, process
from unidecode import unidecode

from botapuestas.core.names import normalize_name

ACCEPT_SCORE = 88.0
ACCEPT_MARGIN = 6.0
AMBIGUOUS_SCORE = 80.0
MIN_SCORE = 70.0
# Los alias más cortos (OL, OM, DIM...) solo valen por coincidencia exacta: en difuso
# casan como subcadena de cualquier consulta.
MIN_FUZZY_KEY_LEN = 4


def _literal(name: str) -> str:
    """Como normalize_name pero conservando FC/CF/de...: distingue "Paris FC" de "Paris"."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", unidecode(name).lower().replace(".", "")).split())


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

    def __init__(
        self,
        aliases: dict[str, list[str]],
        source_aliases: dict[str, dict[str, str]] | None = None,
    ):
        self.aliases = aliases
        # Spellings that are unambiguous only inside one data source ("Inter" in football-data is
        # always Inter de Milán, but a bare "Inter" is generic across the whole seed).
        self.source_aliases: dict[str, dict[str, str]] = {}
        for source, mapping in (source_aliases or {}).items():
            for raw, canonical in mapping.items():
                if canonical not in aliases:
                    raise ValueError(f"source alias {source}:{raw!r} -> unknown {canonical!r}")
                self.source_aliases.setdefault(source, {})[_literal(raw)] = canonical
        names = [(n, c) for c, ns in aliases.items() for n in [c, *ns]]
        token_owners: dict[str, set[str]] = {}
        for name, canonical in names:
            for token in normalize_name(name).split():
                token_owners.setdefault(token, set()).add(canonical)
        # nombre literal (con FC, de...) -> canónicos
        self._literal: dict[str, set[str]] = {}
        # alias normalizado -> canónicos que lo reclaman
        self._index: dict[str, set[str]] = {}
        for name, canonical in names:
            literal, key = _literal(name), normalize_name(name)
            if literal:
                self._literal.setdefault(literal, set()).add(canonical)
            # "Paris FC" -> "paris" o "Racing Club" -> "racing" son palabras genéricas
            # si otro club las comparte: solo valen en su forma literal.
            weak = literal != key and " " not in key and token_owners[key] != {canonical}
            if key and not weak:
                self._index.setdefault(key, set()).add(canonical)

    @classmethod
    def from_seed(cls) -> "TeamMatcher":
        data = resources.files("botapuestas.data")

        def load(name: str):
            return json.loads(data.joinpath(name).read_text(encoding="utf-8"))

        return cls(load("team_aliases.json"), load("source_aliases.json"))

    def match_source(self, source: str, query: str) -> str | None:
        """Canonical for ``query`` if it is a seed alias scoped to ``source``; else None."""
        return self.source_aliases.get(source, {}).get(_literal(query))

    def match(self, query: str, restrict_to: Iterable[str] | None = None) -> MatchResult:
        key = normalize_name(query)
        if not key:
            return MatchResult(None, 0.0, [])
        allowed = set(restrict_to) if restrict_to is not None else None

        def visible(owners: set[str]) -> set[str]:
            return owners if allowed is None else owners & allowed

        exact = visible(self._literal.get(_literal(query), set())) or visible(
            self._index.get(key, set())
        )
        if len(exact) == 1:
            return MatchResult(next(iter(exact)), 100.0, list(exact))
        if len(exact) > 1:
            return MatchResult(None, 100.0, sorted(exact))

        choices = [
            k
            for k, owners in self._index.items()
            if len(k) >= MIN_FUZZY_KEY_LEN and visible(owners)
        ]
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


def match_in_competition(
    matcher: TeamMatcher, query: str, known: Iterable[str], *, source: str | None = None
) -> MatchResult:
    """Resuelve ``query`` usando los equipos ya vistos en la competición solo como desempate.

    Un alias de la semilla propio de ``source`` (p. ej. "Inter" en football-data) gana a todo.

    Un resultado restringido a ``known`` se acepta directamente solo si es exacto; si no, manda
    la semilla completa (un recién ascendido como "Paris FC" casa exacto con su canónico aunque
    aún no sea conocido). La restricción solo desempata cuando la semilla completa es ambigua y
    el candidato restringido está entre sus candidatos difusos.
    """
    if source is not None and (scoped := matcher.match_source(source, query)) is not None:
        return MatchResult(scoped, 100.0, [scoped])
    known = list(known)
    restricted = matcher.match(query, restrict_to=known) if known else None
    if restricted is not None and restricted.canonical is not None and restricted.score >= 100:
        return restricted
    full = matcher.match(query)
    if full.canonical is not None:
        return full
    if (
        restricted is not None
        and restricted.canonical is not None
        and restricted.canonical in full.candidates
    ):
        return restricted
    return full
