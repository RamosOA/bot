"""Normalización de nombres de equipos."""

import re

from unidecode import unidecode

STOPWORDS = frozenset(
    {"fc", "cf", "cd", "sc", "ac", "afc", "club", "de", "del", "la", "el", "sad", "ssc"}
)


def normalize_name(name: str) -> str:
    """Pasa a minúsculas sin tildes ni signos y sin tokens genéricos (FC, CF, de...)."""
    text = unidecode(name).lower().replace(".", "")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    tokens = text.split()
    kept = [t for t in tokens if t not in STOPWORDS]
    return " ".join(kept or tokens)
