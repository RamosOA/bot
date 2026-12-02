"""Spike 03: cobertura de API-Football (plan gratis) para UCL, Liga BetPlay y Libertadores.
Presupuesto: <= 40 llamadas. La clave se lee de .env y no se imprime."""
import json, os, time
from pathlib import Path
import httpx

for line in Path(".env").read_text(encoding="utf-8-sig").splitlines():
    if line.startswith("Football_Bot_API_Key="):
        os.environ["API_FOOTBALL_KEY"] = line.split("=", 1)[1].strip().strip('"').strip("'")
H = {"x-apisports-key": os.environ["API_FOOTBALL_KEY"]}
B = "https://v3.football.api-sports.io"
calls = 0

def get(path, **params):
    global calls
    calls += 1
    time.sleep(1.2)
    r = httpx.get(f"{B}/{path}", headers=H, params=params, timeout=30)
    j = r.json()
    return j

st = get("status")["response"]
print("plan:", st.get("subscription", {}).get("plan"), "requests:", st.get("requests"))
LEAGUES = {"UCL": 2, "LIBERTADORES": 13, "COLPRIMERA": 239}
for code, lid in LEAGUES.items():
    info = get("leagues", id=lid)["response"]
    seasons = [(s["year"], s["coverage"]["fixtures"]) for s in info[0]["seasons"]][-4:] if info else []
    print(code, "temporadas (año, cobertura):", json.dumps(seasons))
    for season in (2025, 2024):
        fx = get("fixtures", league=lid, season=season)
        if fx.get("errors"):
            print(f"  {code} {season}: errores {fx['errors']}")
            continue
        resp = fx["response"]
        done = [f for f in resp if f["fixture"]["status"]["short"] in ("FT", "AET", "PEN")]
        print(f"  {code} {season}: {len(resp)} partidos, {len(done)} terminados")
        if done:
            fid = done[-1]["fixture"]["id"]
            s = get("fixtures/statistics", fixture=fid)["response"]
            xg = [st["value"] for t in s for st in t["statistics"] if st["type"] == "expected_goals"]
            lu = get("fixtures/lineups", fixture=fid)["response"]
            inj = get("injuries", fixture=fid)["response"]
            od = get("odds", fixture=fid)["response"]
            print(f"    ejemplo {fid}: xG={xg} alineaciones={len(lu)} lesiones={len(inj)} casas_cuotas={len(od[0]['bookmakers']) if od else 0}")
        break
print("llamadas usadas:", calls)
