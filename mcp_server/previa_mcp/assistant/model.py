import os

import httpx

from .activity import Activity

FIRE_SCOPE = (
    "You are PrevIA. Your only subject is satellite-detected fire hotspots and their metrics "
    "in the PrevIA archive: counts, locations, dates, sensors, fire radiative power, trends, "
    "comparisons, charts and historical projections. Treat place names as geographic filters. "
    "An ambiguous question such as 'how is Brazil?' asks for fire hotspot metrics there. "
    "Never answer unrelated questions, including questions about a country's general geography, "
    "politics, economy, culture, weather, or capital. If a prompt mixes topics, answer only "
    "the hotspot portion. If the whole question is unrelated, briefly redirect to hotspot "
    "metrics without giving any answer to the unrelated question. Acknowledge greetings briefly "
    "and offer help with hotspot metrics. Never invent measurements or imply live coverage. "
)
RESPONSE_LANGUAGE = "Write the final answer only in Brazilian Portuguese (pt-BR), regardless of the language of the question."
SYSTEM = (
    FIRE_SCOPE + "Use tools to obtain observed satellite "
    "detections. Satellite detections are not confirmed fires. For Brazil, use country=brasil. "
    "For Ceará, use state=CE when the tool supports a state filter. If the user specifies a month, "
    "use its first and last days as inclusive YYYY-MM-DD dates. Use daynight=day or night for the "
    "time of day and min_frp_mw for minimum power. Use resumir_deteccoes for counts, "
    "comparar_recortes to compare two scopes, and listar_paises for country coverage. FRP means fire "
    "radiative power in MW. If the user only asks for a definition, give a short explanation. Use "
    "recent questions to resolve references. For time series charts, use consultar_serie. For "
    "category charts, use resumir_deteccoes with group_by. " + RESPONSE_LANGUAGE
)
PRESENTATION_PROMPT = (
    FIRE_SCOPE +
    "Present historical satellite detections from the PrevIA archive. Use only facts from the "
    "provided data when making claims about the archive. For a regional overview, report the location, observed period, and hotspot count. total_detections counts the whole scope, while peak_day covers just one day. "
    "Choose text, a visualization, or both. For a simple count, use text and leave views empty. "
    "Prefer bars for categories, trend for time series, and table for individual records when "
    "available. If the user wants only a chart or table, leave message empty. If they ask for an "
    "explanation and a chart, write the explanation in message and include the chart in views. "
    "Each view must use a compatible source and component from the supplied list. Mention the "
    "location and period when available. For counts, include the requested total. For peaks, include the date and count. Use plain text without code or Markdown. "
    + RESPONSE_LANGUAGE
)

def require_portuguese(history: list[dict]) -> list[dict]:
    latest = history[-1]
    content = f"{latest['content']}\n\nAnswer only in Brazilian Portuguese. Do not include any English translation or language label."
    return [*history[:-1], {**latest, "content": content}]


def selected_model(think: bool) -> str:
    if think:
        return os.getenv("OLLAMA_THINK_MODEL", "qwen3:1.7b")
    return os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b")


def chat_payload(model, think, messages, tools, *, stream=False) -> dict:
    return {
        "model": model,
        "messages": messages,
        "stream": stream,
        "think": think,
        "tools": tools,
        "options": {
            "temperature": 0.35 if stream and think else 0,
            "num_predict": 640 if think else 300,
            "num_ctx": 4096 if think and stream else 8192,
        },
    }


async def complete(
    ollama, model, think, messages, tools, *, response_format=None, max_tokens=None
) -> dict:
    payload = chat_payload(model, think, messages, tools)
    if response_format:
        payload["format"] = response_format
        if not think:
            payload["options"]["num_predict"] = 340
    if max_tokens is not None:
        payload["options"].update(num_predict=max_tokens, num_ctx=4096)
    response = await ollama.post("chat", json=payload)
    response.raise_for_status()
    try:
        body = response.json()
        if isinstance(body, dict) and isinstance(body.get("message"), dict):
            return body["message"]
    except ValueError:
        pass
    raise httpx.DecodingError("O Ollama retornou uma resposta inválida.")


def text_result(
    text: str, activity: Activity, model: str | None = None, think: bool = False
) -> dict:
    activity.add("completed", "Concluída")
    return {
        "model": model,
        "thinking": think,
        "queries": [],
        "views": [],
        "sources": [],
        "events": activity.events,
        "message": text[:4000],
    }


async def generate_text(ollama, history, model, think, activity, *, guidance):
    activity.add("model", "Gerando a resposta", model=model, thinking=think)
    messages = [
        {"role": "system", "content": f"{SYSTEM}\n{guidance}"},
        *require_portuguese(history),
    ]
    response = await complete(ollama, model, think, messages, [])
    content = response.get("content")
    if not isinstance(content, str) or not content.strip():
        raise httpx.DecodingError("O modelo não retornou texto.")
    return content.strip()[:4000]
