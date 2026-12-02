# Spike 04 — LLM gratuito con herramientas en español

- **Fecha:** 2026-12-02
- **Método:** `spikes/llm/tool_calling.py` envía los 12 mensajes de `spikes/llm/cases.json` (español colombiano coloquial, errores de escritura, apodos y un mensaje que no requiere herramienta) a 3 herramientas falsas: `buscar_equipo`, `analizar_partido` y `armar_combinada`.
  - Se usa temperatura 0, con una pausa de 1,5 s entre llamadas.
  - Las llamadas salen desde el PC del usuario (IP colombiana).

## Resultados

| Proveedor | Modelo | Herramienta correcta | Argumentos correctos | Errores | p50 | p95 |
|---|---|---|---|---|---|---|
| Groq | `qwen/qwen3.8-27b` | **12/12** | **12/12** | 0 | **1,04 s** | 1,41 s |
| Gemini | `gemini-3.5-flash-lite` | 12/12 | 11/12 | 0 | 1,24 s | 1,78 s |
| Groq | `openai/gpt-oss-120b` | 12/12 | 11/12 | 0 | 1,08 s | 1,24 s |
| OpenRouter | `nvidia/nemotron-3-ultra-550b-a55b:free` | 12/12 | 9/12 | 0 | 3,24 s | 5,31 s |
| Gemini | `gemini-3.5-flash` | 10/12 | 10/12 | 2 (503) | 45,8 s | 52,4 s |
| OpenRouter | `google/gemma-4-31b-it:free` | 0/12 | 0/12 | 12 (429) | — | — |

Observaciones:

- `gemini-3.5-flash` estaba saturado: 2 errores 503 y unos 45 s por respuesta. No sirve como principal.
- El modelo gratuito de Gemma en OpenRouter tenía el cupo agotado (429). Los modelos `:free` de OpenRouter dependen de la carga del momento.
- Ningún modelo llamó a una herramienta para "gracias parce, eres un crack", que era lo esperado.

## Veredicto: cadena de respaldo para el asistente (spec §11)

1. **Groq `qwen/qwen3.8-27b`**, el principal: acertó todo y es el más rápido.
2. **Gemini `gemini-3.5-flash-lite`**.
3. **Groq `openai/gpt-oss-120b`**.
4. **OpenRouter `nvidia/nemotron-3-ultra-550b-a55b:free`**, último recurso.
5. Modo sin LLM: menú de botones.

**Cambio respecto al spec:** el "modelo local en la VM" desaparece. Con el plan B no hay VM, y Cloudflare Workers no puede ejecutar un modelo local. En su lugar hay más proveedores en la cadena y el modo de botones.

## Impacto en el plan 1D (Telegram)

- El cliente de LLM usa la API compatible con OpenAI (Groq y OpenRouter) más un adaptador para Gemini.
- Tiempo máximo de espera por proveedor: 8 s; si se supera, pasa al siguiente.
- Antes de 1D hay que medir los límites diarios reales de Groq con más volumen.
- Las cifras de la respuesta siempre salen de las herramientas, nunca del modelo (spec §11).
