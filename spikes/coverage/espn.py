"""Spike 03b: API pública de ESPN (sin clave) para partidos actuales, alineaciones y bajas."""
import time, httpx
B = "https://site.api.espn.com/apis/site/v2/sports/soccer"
for slug in ["col.1", "conmebol.libertadores", "uefa.champions", "eng.1", "esp.1"]:
    time.sleep(1.5)
    r = httpx.get(f"{B}/{slug}/scoreboard", timeout=30, headers={"User-Agent": "Mozilla/5.0"})
    ev = r.json().get("events", []) if r.status_code == 200 else []
    print(slug, r.status_code, len(ev), "eventos", [e["name"] for e in ev[:2]])
    if ev:
        eid = ev[0]["id"]; time.sleep(1.5)
        s = httpx.get(f"{B}/{slug}/summary", params={"event": eid}, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        j = s.json() if s.status_code == 200 else {}
        rosters = j.get("rosters", [])
        print("   summary", s.status_code, "rosters:", len(rosters), "jugadores:", sum(len(x.get("roster", [])) for x in rosters),
              "injuries:", len(j.get("injuries", [])), "keys:", sorted(j.keys())[:14])
