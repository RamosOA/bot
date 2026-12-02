import pytest

from botapuestas.core.names import normalize_name


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Atlético de Madrid", "atletico madrid"),
        ("Bayern München", "bayern munchen"),
        ("FC Barcelona", "barcelona"),
        ("Paris Saint-Germain F.C.", "paris saint germain"),
        ("  AC  Milan ", "milan"),
        ("Atl. Nacional", "atl nacional"),
        ("FC", "fc"),
    ],
)
def test_normalize_name(raw, expected):
    assert normalize_name(raw) == expected
