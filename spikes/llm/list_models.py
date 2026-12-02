"""Spike: lista modelos disponibles por proveedor (sin imprimir claves)."""
import os, httpx
from pathlib import Path

def load_env(p=".env"):
    m = {"Gemini_Bot_API_Key": "GEMINI_API_KEY", "Groq_Bot_API_Key": "GROQ_API_KEY",
         "OpenRouter_Bot_API_Key": "OPENROUTER_API_KEY", "Football_Bot_API_Key": "API_FOOTBALL_KEY"}
    for line in Path(p).read_text(encoding="utf-8-sig").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(m.get(k.strip(), k.strip()), v.strip().strip('"').strip("'"))

load_env()
g = httpx.get("https://generativelanguage.googleapis.com/v1beta/models", params={"key": os.environ["GEMINI_API_KEY"], "pageSize": 200}, timeout=30)
print("GEMINI", g.status_code, [m["name"].split("/")[-1] for m in g.json().get("models", []) if "generateContent" in m.get("supportedGenerationMethods", []) and "flash" in m["name"]][:15])
q = httpx.get("https://api.groq.com/openai/v1/models", headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"}, timeout=30)
print("GROQ", q.status_code, sorted(m["id"] for m in q.json().get("data", []))[:30])
o = httpx.get("https://openrouter.ai/api/v1/models", timeout=30)
free = [m["id"] for m in o.json()["data"] if m["id"].endswith(":free") and "tools" in (m.get("supported_parameters") or [])]
print("OPENROUTER", o.status_code, free[:25])
