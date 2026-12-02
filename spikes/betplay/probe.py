"""Spike: lectura de cuotas públicas de BetPlay (plataforma Kambi) sin sesión.

Uso:
    uv run --with httpx spikes/betplay/probe.py --path football/england/premier_league
    uv run --with httpx spikes/betplay/probe.py --event 1028072713
"""

import argparse
import json
import time
from pathlib import Path

import httpx

BASE = "https://us.offering-api.kambicdn.com/offering/v2018/betplay"
PARAMS = {"lang": "es_CO", "market": "CO", "client_id": "200", "channel_id": "1"}
OUT = Path(__file__).parent / "out"


def fetch(url: str, params: dict) -> tuple[int, float, dict | None]:
    t0 = time.perf_counter()
    r = httpx.get(url, params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
    dt = time.perf_counter() - t0
    return r.status_code, dt, (r.json() if r.status_code == 200 else None)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--path", help="ruta Kambi, p. ej. football/england/premier_league")
    ap.add_argument("--event", help="id de evento Kambi")
    a = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    if a.path:
        url = f"{BASE}/listView/{a.path}/all/matches.json"
        code, dt, data = fetch(url, {**PARAMS, "useCombined": "true"})
        n = len(data["events"]) if data else 0
        print(f"listView {a.path}: HTTP {code} en {dt:.2f}s, {n} eventos")
        name = "listview_" + a.path.replace("/", "_")
    else:
        url = f"{BASE}/betoffer/event/{a.event}.json"
        code, dt, data = fetch(url, {**PARAMS, "includeParticipants": "true", "onlyMain": "false"})
        n = len(data["betOffers"]) if data else 0
        print(f"betoffer {a.event}: HTTP {code} en {dt:.2f}s, {n} mercados")
        name = f"event_{a.event}"
    if data:
        (OUT / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
