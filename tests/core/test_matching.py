import pytest

from botapuestas.core.matching import MatchResult, TeamMatcher


@pytest.fixture(scope="module")
def matcher():
    return TeamMatcher.from_seed()


@pytest.mark.parametrize(
    ("query", "canonical"),
    [
        ("atleti", "Atlético de Madrid"),
        ("man utd", "Manchester United"),
        ("PSG", "Paris Saint-Germain"),
        ("millos", "Millonarios"),
        ("bayern munchen", "Bayern München"),
        ("Man United", "Manchester United"),
        ("Nott'm Forest", "Nottingham Forest"),
        ("Ath Madrid", "Atlético de Madrid"),
        ("Wolverhampton Wanderers", "Wolverhampton Wanderers"),
        ("Atlético Nacional S.A", "Atlético Nacional"),
        ("Millonarios FC", "Millonarios"),
        ("Once Caldas Manizales", "Once Caldas"),
        ("América de Cali", "América de Cali"),
        ("Inter Milan", "Inter de Milán"),
        ("M'gladbach", "Borussia Mönchengladbach"),
    ],
)
def test_match_ok(matcher, query, canonical):
    assert matcher.match(query).canonical == canonical


def test_atletico_is_ambiguous(matcher):
    r = matcher.match("atletico")
    assert r.canonical is None
    assert r.ambiguous
    assert {"Atlético de Madrid", "Atlético Nacional"} <= set(r.candidates)


@pytest.mark.parametrize("query", ["real", "inter", "nacional"])
def test_generic_words_not_resolved(matcher, query):
    r = matcher.match(query)
    assert r.canonical is None


def test_restrict_to_resolves_ambiguity(matcher):
    r = matcher.match("atletico", restrict_to=["Atlético de Madrid", "Real Betis"])
    assert r.canonical == "Atlético de Madrid"


def test_no_match(matcher):
    r = matcher.match("xyzxyz")
    assert r.canonical is None
    assert r.candidates == []
    assert not r.ambiguous


def test_empty_query(matcher):
    assert matcher.match("   ").canonical is None


def test_matchresult_ambiguous_property():
    assert MatchResult(None, 85.0, ["a", "b"]).ambiguous
    assert not MatchResult("a", 100.0, ["a"]).ambiguous
    assert not MatchResult(None, 0.0, []).ambiguous


def test_seed_has_no_shared_alias(matcher):
    from collections import defaultdict

    from botapuestas.core.names import normalize_name

    owners = defaultdict(set)
    for canonical, aliases in matcher.aliases.items():
        for a in [canonical, *aliases]:
            owners[normalize_name(a)].add(canonical)
    shared = {k: v for k, v in owners.items() if len(v) > 1}
    assert shared == {}


# --- Ruta difusa (typos) contra el seed ---


@pytest.mark.parametrize(
    ("query", "canonical"),
    [
        ("Manchester Untd", "Manchester United"),
        ("Liverpol", "Liverpool"),
        ("Tottenam", "Tottenham Hotspur"),
        ("Arsenl", "Arsenal"),
    ],
)
def test_fuzzy_typo_accepted(matcher, query, canonical):
    r = matcher.match(query)
    assert r.canonical == canonical
    assert 88 <= r.score < 100


def test_fuzzy_margin_rejects_close_second(matcher):
    # "Barcelon" queda a menos de 6 puntos de "Barcelona de Guayaquil".
    r = matcher.match("Barcelon")
    assert r.canonical is None and r.ambiguous
    assert {"Barcelona", "Barcelona de Guayaquil"} <= set(r.candidates)
    restricted = matcher.match("Barcelon", restrict_to=["Barcelona", "Real Madrid"])
    assert restricted.canonical == "Barcelona"


def test_short_aliases_do_not_fuzzy_match_substrings(matcher):
    # "ol" (Lyon) no debe colarse como candidato de "liverpol".
    assert "Olympique de Lyon" not in matcher.match("Liverpol").candidates


# --- Umbrales con alias construidos a mano ---

QUERY = "alfa beta"


def _m(**aliases: str) -> TeamMatcher:
    return TeamMatcher({name: [alias] for name, alias in aliases.items()})


def test_accept_when_far_from_second():
    # 94.7 frente a 77.8 (< 80): acepta.
    r = _m(A="alfa betaa", B="alfa bxxa").match(QUERY)
    assert r.canonical == "A"


def test_accept_with_second_above_80_but_margin_ok():
    # 94.7 frente a 84.2: margen > 6, acepta aunque el segundo supere 80.
    assert _m(A="alfa betaa", B="alpha beta").match(QUERY).canonical == "A"


def test_margin_below_6_is_ambiguous():
    # 94.7 frente a 88.9: margen 5.8 < 6.
    r = _m(A="alfa betaa", B="alfa bata").match(QUERY)
    assert r.canonical is None and r.ambiguous
    assert r.candidates == ["A", "B"]


def test_two_canonicals_above_80_below_88_is_ambiguous():
    r = _m(A="alfa bexxa", B="alpha beta").match(QUERY)  # ambos 84.2
    assert r.canonical is None and r.ambiguous
    assert sorted(r.candidates) == ["A", "B"]


def test_single_candidate_between_80_and_88_is_not_accepted():
    r = _m(A="alfa bexxa").match(QUERY)  # 84.2
    assert r.canonical is None and not r.ambiguous
    assert r.candidates == ["A"]
    assert 80 <= r.score < 88


def test_low_confidence_between_70_and_80_returns_hint_only():
    r = _m(A="alfa bxxxa").match(QUERY)  # 73.7
    assert r.canonical is None and not r.ambiguous
    assert r.candidates == ["A"]


def test_below_70_returns_nothing():
    r = _m(A="zzzzzz").match(QUERY)
    assert r.canonical is None and r.candidates == [] and r.score == 0.0


def test_exact_alias_shared_by_two_canonicals_is_ambiguous():
    m = TeamMatcher({"A": ["Nombre Compartido"], "B": ["nombre compartido"]})
    r = m.match("Nombre Compartido")
    assert r.canonical is None and r.ambiguous and r.score == 100.0
    assert r.candidates == ["A", "B"]
    assert m.match("Nombre Compartido", restrict_to=["A"]).canonical == "A"


# --- Palabras genéricas: se resuelven por ambigüedad, no por alias ---


@pytest.mark.parametrize("query", ["Paris", "Cali", "Racing", "Medellín", "Internacional"])
def test_generic_words_are_ambiguous(matcher, query):
    r = matcher.match(query)
    assert r.canonical is None
    assert r.ambiguous, r


def test_qualified_names_still_resolve(matcher):
    assert matcher.match("Paris FC").canonical == "Paris FC"
    assert matcher.match("Racing Club").canonical == "Racing Club"
    assert matcher.match("SC Internacional").canonical == "Internacional de Porto Alegre"
    ligue1 = ["Paris FC", "Paris Saint-Germain", "Lyon"]
    assert matcher.match("Paris FC", restrict_to=ligue1).canonical == "Paris FC"
    assert matcher.match("Paris SG", restrict_to=ligue1).canonical == "Paris Saint-Germain"


def test_match_in_competition_prefers_exact_seed_over_fuzzy_known(matcher):
    from botapuestas.core.matching import match_in_competition

    assert match_in_competition(matcher, "Paris FC", ["Paris Saint-Germain"]).canonical == (
        "Paris FC"
    )
    # La restricción sigue desempatando candidatos difusos (R6).
    known = ["Atlético de Madrid", "Real Betis"]
    assert match_in_competition(matcher, "atletico", known).canonical == "Atlético de Madrid"
    assert match_in_competition(matcher, "Barcelon", ["Barcelona"]).canonical == "Barcelona"


def test_source_aliases_are_scoped_and_validated():
    m = TeamMatcher(
        {"Inter de Milán": ["Inter Milan"]}, {"footballdata": {"Inter": "Inter de Milán"}}
    )
    assert m.match_source("footballdata", "inter") == "Inter de Milán"
    assert m.match_source("understat", "Inter") is None
    assert m.match("Inter").score < 100
    with pytest.raises(ValueError, match="unknown"):
        TeamMatcher({"A": []}, {"footballdata": {"X": "B"}})
