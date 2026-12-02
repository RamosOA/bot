"""Spike 04: function calling en español con LLMs gratuitos.

Mide por proveedor/modelo: herramienta correcta, argumentos correctos y latencia.
Las claves se leen de .env y nunca se imprimen.
Uso: uv run --no-project --with httpx python spikes/llm/tool_calling.py
"""

import json
import os
import statistics
import time
import unicodedata
from pathlib import Path

import httpx

SYSTEM = (
    "Eres el asistente de apuestas deportivas de un usuario colombiano. Si el mensaje pide "
    "información de un equipo, analizar un partido o armar una combinada, llama a la herramienta "
    "adecuada con los argumentos tal como los escribió el usuario. Si no hace falta herramienta, "
    "responde breve sin llamar a ninguna."
)
TOOLS = [
    {"name": "buscar_equipo", "description": "Busca un equipo de fútbol por nombre o apodo.",
     "parameters": {"type": "object", "properties": {"nombre": {"type": "string"}}, "required": ["nombre"]}},
    {"name": "analizar_partido", "description": "Analiza un partido entre local y visitante.",
     "parameters": {"type": "object", "properties": {"local": {"type": "string"}, "visitante": {"type": "string"}},
                    "required": ["local", "visitante"]}},
    {"name": "armar_combinada", "description": "Arma una combinada con una cuota objetivo y un nivel de riesgo.",
     "parameters": {"type": "object", "properties": {"cuota_objetivo": {"type": "number"},
                                                     "riesgo": {"type": "string", "enum": ["bajo", "medio", "alto"]}},
                    "required": ["cuota_objetivo"]}},
]
MODELS = [
    ("gemini", "gemini-3.5-flash"), ("gemini", "gemini-3.5-flash-lite"),
    ("groq", "openai/gpt-oss-120b"), ("groq", "qwen/qwen3.8-27b"),
    ("openrouter", "google/gemma-4-31b-it:free"), ("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free"),
]


def load_env(path: str = ".env") -> None:
    alias = {"Gemini_Bot_API_Key": "GEMINI_API_KEY", "Groq_Bot_API_Key": "GROQ_API_KEY",
             "OpenRouter_Bot_API_Key": "OPENROUTER_API_KEY", "Football_Bot_API_Key": "API_FOOTBALL_KEY"}
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(alias.get(k.strip(), k.strip()), v.strip().strip('"').strip("'"))


def norm(s: object) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return " ".join(s.split())


def call_openai_compat(base: str, key: str, model: str, msg: str) -> tuple[str | None, dict]:
    body = {"model": model, "temperature": 0, "messages": [{"role": "system", "content": SYSTEM},
                                                           {"role": "user", "content": msg}],
            "tools": [{"type": "function", "function": t} for t in TOOLS]}
    r = httpx.post(f"{base}/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"}, timeout=90)
    r.raise_for_status()
    calls = r.json()["choices"][0]["message"].get("tool_calls") or []
    if not calls:
        return None, {}
    f = calls[0]["function"]
    return f["name"], json.loads(f.get("arguments") or "{}")


def call_gemini(model: str, msg: str) -> tuple[str | None, dict]:
    body = {"systemInstruction": {"parts": [{"text": SYSTEM}]},
            "contents": [{"role": "user", "parts": [{"text": msg}]}],
            "tools": [{"functionDeclarations": TOOLS}], "generationConfig": {"temperature": 0}}
    r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                   params={"key": os.environ["GEMINI_API_KEY"]}, json=body, timeout=90)
    r.raise_for_status()
    for p in r.json()["candidates"][0]["content"].get("parts", []):
        if "functionCall" in p:
            return p["functionCall"]["name"], p["functionCall"].get("args", {})
    return None, {}


def run_one(provider: str, model: str, msg: str) -> tuple[str | None, dict]:
    if provider == "gemini":
        return call_gemini(model, msg)
    if provider == "groq":
        return call_openai_compat("https://api.groq.com/openai/v1", os.environ["GROQ_API_KEY"], model, msg)
    return call_openai_compat("https://openrouter.ai/api/v1", os.environ["OPENROUTER_API_KEY"], model, msg)


def args_ok(expected: dict, got: dict) -> bool:
    for k, v in expected.items():
        if k not in got:
            return False
        if isinstance(v, (int, float)):
            try:
                if abs(float(got[k]) - v) > 0.01 * max(1, v):
                    return False
            except (TypeError, ValueError):
                return False
        elif norm(v) not in norm(got[k]) and norm(got[k]) not in norm(v):
            return False
    return True


def main() -> None:
    load_env()
    cases = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
    results = []
    for provider, model in MODELS:
        ok_tool = ok_args = errors = 0
        lat: list[float] = []
        for c in cases:
            t0 = time.perf_counter()
            try:
                name, args = run_one(provider, model, c["msg"])
            except Exception as e:  # noqa: BLE001 - spike: contar y seguir
                errors += 1
                print(f"  {model}: ERROR {type(e).__name__} {str(e)[:120]}")
                time.sleep(2)
                continue
            lat.append(time.perf_counter() - t0)
            if name == c["tool"]:
                ok_tool += 1
                if c["tool"] is None or args_ok(c["args"], args):
                    ok_args += 1
            time.sleep(1.5)
        p50 = statistics.median(lat) if lat else float("nan")
        p95 = sorted(lat)[max(0, int(len(lat) * 0.95) - 1)] if lat else float("nan")
        row = {"provider": provider, "model": model, "tool_ok": ok_tool, "args_ok": ok_args,
               "errors": errors, "n": len(cases), "p50_s": round(p50, 2), "p95_s": round(p95, 2)}
        results.append(row)
        print(json.dumps(row))
    Path(__file__).with_name("out").mkdir(exist_ok=True)
    Path(__file__).with_name("out").joinpath("results.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
