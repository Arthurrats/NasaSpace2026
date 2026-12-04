import asyncio
import json
import re

import httpx
from pydantic import ValidationError

from .activity import Activity
from .intent import question_text
from .model import PRESENTATION_PROMPT, complete, require_portuguese
from .presentation import Presentation, charts_allowed, presentation_data, select_presentation


async def present(
    ollama,
    activity: Activity,
    queries: list[dict],
    history: list[dict],
    model: str,
    think: bool,
    incomplete: bool,
    adaptive: bool = False,
) -> tuple[str, list[dict], bool]:
    question = question_text(history[-1]["content"])
    show_table = re.search(r"\btabela\b", question) and not re.search(r"\bsem tabela\b", question)
    show_charts = charts_allowed(question) and (
        re.search(r"\b(?:grafico|visualizacao)\b", question)
        or any(query["data"].get("charts") for query in queries)
    )
    expects_view = bool(show_table or show_charts)
    if expects_view:
        activity.add(
            "step_start", "Preparando gráficos e tabelas", stage="visualização", status="running",
            narration=(
                "Vou preparar os gráficos e organizar os indicadores na resposta."
                if show_charts else "Vou organizar os resultados em uma tabela."
            ),
        )
    activity.add(
        "model", "Escolhendo como apresentar os dados", model=model, thinking=think,
        narration=None if expects_view else "Vou organizar os indicadores no texto da resposta.",
    )
    data = json.dumps(presentation_data(queries), ensure_ascii=False)
    status = " Some requested steps returned no result. Mention this limitation." if incomplete else ""
    messages = [
        {"role": "system", "content": f"{PRESENTATION_PROMPT}{status}\nData: {data}"},
        *require_portuguese(
            [item for item in history if item["role"] == "user"][-3:]
        ),
    ]
    decision = None
    try:
        async with asyncio.timeout(52 if think else 48):
            response = await complete(
                ollama,
                model,
                think,
                messages,
                [],
                response_format=Presentation.model_json_schema(),
                max_tokens=480 if think else 200,
            )
        if isinstance(content := response.get("content"), str):
            decision = Presentation.model_validate_json(content)
    except (TimeoutError, httpx.HTTPError, ValidationError):
        activity.add("model_error", "Apresentando os dados recuperados")
    message, views = select_presentation(
        decision,
        history[-1]["content"],
        queries,
        adaptive=adaptive,
    )
    if views:
        if not expects_view:
            activity.add(
                "step_start", "Preparando gráficos e tabelas",
                stage="visualização", status="running",
            )
        activity.add(
            "step_done", "Visualização preparada", stage="visualização", status="done",
            detail=" · ".join(
                f"{view['title']} (sem pontos no recorte)"
                if view["component"] == "trend" and not any(
                    queries[view["source"] - 1]["data"].get(key)
                    for key in ("data", "months", "observed", "predictions")
                )
                else view["title"]
                for view in views
            ),
        )
    elif expects_view:
        activity.add(
            "step_skip", "Sem visualização nesta resposta", stage="visualização",
            status="skipped", detail="Nenhum gráfico ou tabela preparado.",
        )
    return message, views, decision is not None
