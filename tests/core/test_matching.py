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
