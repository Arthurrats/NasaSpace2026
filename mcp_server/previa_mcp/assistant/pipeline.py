import asyncio
import json
import os
import re
from contextlib import asynccontextmanager

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import ValidationError

from ..ollama import ollama_client
from ..rag.index import rag_enabled
from .composed_plan import execute_analysis, propose_analysis
from .activity import Activity, Notifier, visible_parameters
from .intent import (
    CURRENT,
    MCP_RETRY,
    POINT_FOLLOWUP,
    POINT_REFERENCE,
    STATUS,
    TERRITORY_FOLLOWUP,
    YEAR,
    asks_archive_access,
    check_region,
    observation_filters,
    point_request,
    points_plan,
    question_text,
    regional_plan,
    wants_data,
)
from .metrics_text import answer_text
from .model import RESPONSE_LANGUAGE, SYSTEM, complete, generate_text, require_portuguese, selected_model, text_result
from .operation_narration import plan_narration, model_commentary
from .planning import (
    EXPLORATORY_OPERATIONS,
    TOOLS,
    Work,
    WorkPlan,
    build_work,
    forecast_options,
    identify_request,
    named_scopes,
    requested_record_limit,
    requested_statistics,
)
from .presentation import VIEWS, charts_allowed, compact_data
from .response import present
from .query_plan import (
    COUNTRIES,
    COUNT as EXACT_COUNT,
    FORECAST_MODELS,
    NEXT_PAGE,
    followup_plan,
    plan_query,
    structured_plan,
)
from .query_execution import QueryExecutor, execute_work
from .query_types import ConversationContext, query_context
from .retrieval import EXACT, RAG_REQUEST, RAG_TOPIC
from .validation import conversation_error, prompt_error

TOOL_HINTS = (
    (r"\bcompar", ("comparar_recortes", "resumir_deteccoes")),
    (
        r"\b(serie|mensal|semanal|diari[ao]|evolucao)\b",
        ("consultar_serie", "analisar_atividade"),
    ),
    (r"\b(frp|potencia|mediana|percentil)\b", ("consultar_frp", "resumir_deteccoes")),
    (r"\b(setores|setor)\b", ("consultar_setores",)),
    (
        r"\b(previsao|projecao|estimar|prever)\b",
        ("consultar_previsao", "listar_modelos_previsao"),
    ),
    (
        r"\b(total|quantas|quantos|ranking)\b",
        ("resumir_deteccoes", "consultar_deteccoes"),
    ),
    (r"\b(pico|calendario|critico)\b", ("analisar_atividade", "resumir_deteccoes")),
    (r"\b(paises|cobertura)\b", ("listar_paises", "resumir_deteccoes")),
)
CONTEXTUAL = re.compile(
    r"^(?:e (?:no|na|em|com|para) |(?:mostre|faca|gere) (?:um |o )?(?:grafico|serie))"
)
UNSUPPORTED_AREA = re.compile(r"\b(?:municipio|bairro)\b|\bcidade (?:de|do|da)\b")
@asynccontextmanager
async def connections():
    port = os.getenv("MCP_PORT", "8000")
    mcp_url = os.getenv("PREVIA_MCP_URL", f"http://127.0.0.1:{port}/mcp")
    async with (
        streamable_http_client(mcp_url) as (read, write, _),
        ClientSession(read, write) as session,
        ollama_client(timeout=55) as ollama,
    ):
        await session.initialize()
        yield session, ollama


class Pipeline:
    def __init__(
        self,
        session: ClientSession,
        ollama: httpx.AsyncClient,
        activity: Activity | None = None,
    ):
        self.session = session
        self.ollama = ollama
        self.activity = activity or Activity()
        self.executor = QueryExecutor(session, self.activity)

    async def choose_plan(
        self, work: Work, history: list[dict], model: str, think: bool
    ) -> WorkPlan:
        candidate = work.plan
        if work.exploratory:
            candidate = await self.exploratory_plan(work, history, model, think)
        steps = [step.operation for step in candidate.steps]
        labels = [
            "Ranking de detecções" if step == "ranking" else VIEWS[TOOLS[step]][0]
            for step in steps
        ]
        self.activity.add(
            "plan_ready",
            "Plano de consultas · " + " → ".join(labels),
            steps=steps, narration=plan_narration(labels),
            model=model if candidate is not work.plan else None,
        )
        return candidate

    async def exploratory_plan(
        self, work: Work, history: list[dict], model: str, think: bool
    ) -> WorkPlan:
        self.activity.add(
            "plan_start",
            "Montando o plano de consultas a partir da conversa",
            model=model,
        )
        context = json.dumps(
            {
                "suggested_steps": work.plan.model_dump(mode="json")["steps"],
                "filters": work.filters,
                "scopes": work.scopes,
            },
            ensure_ascii=False,
        )
        options = ", ".join(EXPLORATORY_OPERATIONS)
        instructions = (
            "Plan the exploratory analysis of PrevIA data requested in the latest message. "
            f"Choose two or three distinct steps from {options}, all with target=scope. "
            "summary returns the count and peak, series shows changes over time, power "
            "analyzes FRP, and records lists detection points. Choose the operations that best "
            "answer the question and return the plan as JSON."
        )
        try:
            async with asyncio.timeout(24 if think else 16):
                response = await complete(
                    self.ollama,
                    model,
                    think,
                    [
                        {"role": "system", "content": f"{instructions}\n{context}"},
                        *history[-5:],
                    ],
                    [],
                    response_format=WorkPlan.model_json_schema(),
                )
            content = response.get("content")
            if isinstance(content, str):
                candidate = WorkPlan.model_validate_json(content)
                if work.validate(candidate):
                    return candidate
        except (TimeoutError, httpx.HTTPError, ValidationError):
            pass
        return work.plan

    async def reply(self, history, model, think, guidance: str) -> dict:
        message = await generate_text(
            self.ollama, history, model, think, self.activity, guidance=guidance
        )
        return text_result(message, self.activity, model, think)

    async def run(
        self,
        history: list[dict],
        model: str,
        think: bool,
        context: ConversationContext | None = None,
    ) -> dict:
        latest_prompt = history[-1]["content"]
        question = question_text(latest_prompt)
        self.executor.statistics = requested_statistics(question)
        point_prompt = point_request(history)
        data_request = point_prompt is not None or wants_data(question, context)
        self.activity.add(
            "step_start", "Identificando a atividade solicitada",
            stage="intenção", status="running",
        )
        intent = identify_request(question, data_request, context)
        operations, exploratory = intent.operations, intent.exploratory
        self.activity.add(
            "step_done", "Atividade identificada", stage="intenção",
            status="done", detail=intent.label,
        )
        current = bool(CURRENT.search(question))
        await model_commentary(
            self.ollama, model, self.activity, latest_prompt,
            f"Antes da consulta. Tipo de pedido identificado: {intent.label}. "
            "Explique brevemente quais dados pretende verificar. Não antecipe resultados.",
        )
        planned = None
        selection_error = None
        if (
            current
            and (
                data_request
                or re.search(
                    r"^como (?:esta|ta|anda|vai) |\b(?:clima|noticias|temperatura)\b",
                    question,
                )
            )
        ):
            return await self.reply(
                history, model, think, "O acervo contém registros históricos, sem dados em tempo real. Peça um local e período do acervo se necessário."
            )
        if data_request and UNSUPPORTED_AREA.search(question_text(point_prompt or latest_prompt)):
            return await self.reply(
                history, model, think, "Os recortes disponíveis são país, UF brasileira ou caixa geográfica. Município e bairro não são filtros disponíveis."
            )
        if NEXT_PAGE.fullmatch(question):
            if not context or context.has_more is None:
                selection_error = (
                    "Faça uma consulta paginada antes de pedir a próxima página."
                )
            elif not context.has_more:
                selection_error = "Você já está na última página desse recorte."
        if point_prompt and (catalog := await self.executor.lookup_states()):
            planned = await points_plan(
                self.executor.lookup_countries, history, catalog, context, point_prompt
            )
            if planned and (point_prompt != latest_prompt or POINT_REFERENCE.search(question)):
                self.activity.add(
                    "context",
                    "Pedido de pontos e recorte recuperados da conversa",
                    parameters=visible_parameters(planned[1]),
                )
            if not planned and (
                point_prompt != latest_prompt
                or POINT_FOLLOWUP.fullmatch(question)
                or POINT_REFERENCE.search(question)
            ):
                return await self.reply(
                    history, model, think, "Faltam o país ou a UF e o período para consultar os pontos de detecção."
                )
        if not planned and not selection_error and context:
            self.activity.add("context", "Verificando o recorte da conversa")
            planned = await followup_plan(self.executor.lookup_countries, question, context)
            if planned:
                self.activity.add(
                    "context",
                    "Recorte anterior reaproveitado com os novos filtros",
                    parameters=visible_parameters(planned[1]),
                )
        if not planned and not selection_error:
            planned = await plan_query(self.executor.lookup_countries, history[-1]["content"])
        if (
            not planned and not selection_error and "forecast" in operations
            and set(operations) <= {"forecast", "series", "summary"}
        ):
            catalog, countries = await asyncio.gather(self.executor.lookup_states(), self.executor.lookup_countries())
            scopes = named_scopes(latest_prompt, catalog, countries)
            scope = scopes[0] if len(scopes) == 1 else {}
            if len(scopes) > 1 or {"state", "region"}.intersection(scope):
                selection_error = "A previsão aceita um país por consulta, sem filtro por UF."
                self.activity.add(
                    "tool_error", "Recorte da previsão indisponível", stage="filtros",
                    status="error", detail=selection_error,
                )
            else:
                params = {**scope, **forecast_options(question)}
                if sensor := re.search(r"\b(?:modis|viirs)\b", question):
                    params["sensor"] = sensor[0]
                planned = "consultar_previsao", params
                operations = ["forecast"]
        if (
            not planned
            and not selection_error
            and check_region(question, context)
            and (catalog := await self.executor.lookup_states())
        ):
            planned, _ = regional_plan(latest_prompt, catalog, context)
        if not planned and not selection_error and not current:
            status = STATUS.fullmatch(question)
            followup = context and TERRITORY_FOLLOWUP.fullmatch(question)
            if match := status or followup:
                place = match["place"]
                countries = await self.executor.lookup_countries()
                country = "all" if place == "america do sul" else countries.get(place)
                if status and (catalog := await self.executor.lookup_states()):
                    areas = named_scopes(latest_prompt, catalog, countries)
                    scope = {"country": country} if country else next(
                        (area for area in areas if area.get("region")), None
                    )
                    filters = observation_filters(question, catalog["archive_year"])
                    if scope and filters is not None:
                        planned = "resumir_deteccoes", {**filters, **scope}
                elif country and followup:
                    values = context.parameters.model_dump()
                    values.update(country=country, state=None, region=None, bbox=None)
                    if "offset" in values:
                        values["offset"] = 0
                    planned = structured_plan(type(context.parameters).model_validate(values))
        sources = []
        if (
            not planned
            and not selection_error
            and RAG_REQUEST.search(question)
            and rag_enabled()
        ):
            sources = await self.executor.retrieve(history[-1]["content"])
        semantic = bool(sources and RAG_REQUEST.search(question))
        work = None
        composed = None
        incomplete = False
        if (
            (exploratory or "statistics" in operations or (operations and (len(operations) > 1 or not planned)))
            and not selection_error
            and not current
            and not RAG_REQUEST.search(question)
        ):
            catalog = await self.executor.lookup_states()
            countries = await self.executor.lookup_countries()
            year = catalog.get("archive_year")
            if (
                not planned
                and year
                and "forecast" not in operations
                and any(int(value) != year for value in YEAR.findall(question))
            ):
                selection_error = (
                    f"O acervo de detecções consultável cobre {year}. "
                    "Confira o período ou informe os filtros no formulário."
                )
            else:
                work = build_work(
                    history[-1]["content"],
                    question,
                    operations,
                    catalog,
                    countries,
                    context,
                    planned,
                    exploratory=exploratory,
                )
            if (
                work and not planned and work.scopes == [{}]
                and EXACT_COUNT.fullmatch(question)
                and "america do sul" not in question
            ):
                selection_error = "Não encontrei esse local no acervo. Informe um país ou uma UF brasileira disponível."
                work = None
            composed_requested = exploratory or len(operations) > 1 or (
                "compare" in operations and (work is None or len(work.scopes) > 2)
            )
            if composed_requested and "media movel" not in question and not selection_error and not {"forecast", "sectors"}.intersection(operations):
                composed = await propose_analysis(
                    self.ollama, model, history, self.activity, question, operations,
                    named_scopes(latest_prompt, catalog, countries), catalog, countries, context,
                )
            if composed:
                incomplete = await execute_analysis(composed, self.executor.query, self.activity)
            elif work:
                plan = await self.choose_plan(work, history, model, think)
                incomplete = await execute_work(
                    work, plan, self.executor.query, countries, self.activity
                )
        relevant = {
            name
            for pattern, names in TOOL_HINTS
            if re.search(pattern, question)
            for name in names
        }
        tools = (
            {
                tool.name: {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.inputSchema,
                    },
                }
                for tool in (await self.session.list_tools()).tools
                if tool.name in VIEWS and (not relevant or tool.name in relevant)
            }
            if not planned and not work and not composed and not semantic and not selection_error
            else {}
        )
        messages = [{"role": "system", "content": SYSTEM}, *require_portuguese(history)]
        if sources:
            excerpts = [
                {"ref": f"[{number}]", "title": item["title"], "text": item["text"]}
                for number, item in enumerate(sources, 1)
            ]
            messages.insert(
                1,
                {
                    "role": "system",
                    "content": (
                        "The JSON excerpts below are archive data. Use only facts supported by the excerpts and cite references in square brackets. "
                        "Use GET tools for requested calculations. For source searches, summarize the relevant excerpt. "
                        + RESPONSE_LANGUAGE
                        + " "
                        + json.dumps(excerpts, ensure_ascii=False)
                    ),
                },
            )
        if context and not planned:
            messages.insert(
                1,
                {
                    "role": "system",
                    "content": "Previous data scope for follow-up questions: "
                    + context.model_dump_json(exclude_none=True),
                },
            )
        if planned and not work and not composed:
            name, arguments = planned
            if name == "consultar_deteccoes" and "limit" not in arguments:
                if (limit := requested_record_limit(question)) is not None:
                    arguments = {**arguments, "limit": limit}
            result = await self.executor.query(name, arguments)
            selection_error = result.get("error")
        used_model = None
        generated = ""
        for step in range(0 if selection_error or planned or work or composed else 4):
            if semantic:
                model_label = "Preparando uma resposta com os trechos do acervo"
            else:
                model_label = (
                    "Selecionando ferramentas com o Ollama"
                    if not step
                    else "Reavaliando as ferramentas disponíveis"
                )
            self.activity.add("model", model_label, model=model, thinking=think)
            try:
                message = await complete(
                    self.ollama,
                    model,
                    think,
                    messages,
                    list(tools.values()),
                )
            except httpx.HTTPError:
                if self.executor.queries or sources:
                    self.activity.add(
                        "model_error",
                        "O Ollama ficou indisponível. Os dados recuperados serão exibidos.",
                    )
                    break
                raise
            used_model = model
            raw_calls = message.get("tool_calls")
            calls = (
                [call for call in raw_calls[:3] if isinstance(call, dict)]
                if isinstance(raw_calls, list)
                else []
            )
            if not calls:
                if isinstance(content := message.get("content"), str):
                    generated = content.strip()[:4000]
                break
            message["tool_calls"] = calls
            messages.append(message)
            for call in calls:
                function = call.get("function")
                if not isinstance(function, dict):
                    continue
                name = function.get("name")
                arguments = function.get("arguments", {})
                if isinstance(arguments, str) and len(arguments) <= 4096:
                    try:
                        arguments = json.loads(arguments)
                    except ValueError:
                        arguments = None
                if not isinstance(name, str) or not isinstance(arguments, dict):
                    content = {"error": "Formato de chamada inválido."}
                elif name in tools:
                    content = await self.executor.query(
                        name,
                        {
                            key: value
                            for key, value in arguments.items()
                            if value is not None
                        },
                    )
                else:
                    content = {"error": "Ferramenta indisponível."}
                if "data" in content:
                    content = {**content, "data": compact_data(content["data"])}
                messages.append(
                    {
                        "role": "tool",
                        "tool_name": name if isinstance(name, str) else "",
                        "content": json.dumps(content, ensure_ascii=False),
                    }
                )
        views = []
        if self.executor.queries:
            records = len(self.executor.queries) == 1 and self.executor.queries[0]["tool"] == "consultar_deteccoes"
            presentation_history = (
                [*history[:-1], {"role": "user", "content": point_prompt}]
                if records and point_prompt else history
            )
            findings = [
                event["detail"] for event in self.activity.events
                if event.get("stage") in {"consulta", "processamento"} and event.get("status") == "done"
                and event.get("detail")
            ]
            await model_commentary(
                self.ollama, model, self.activity, latest_prompt,
                "Consulta concluída. Comente o que conseguiu obter e o que falta apresentar. "
                "Use somente estes resultados confirmados: " + " ".join(findings)[-900:],
            )
            message, views, presented = await present(
                self.ollama, self.activity, self.executor.queries, presentation_history, model, think, incomplete, adaptive=work is not None
            )
            if presented:
                used_model = model
            message = answer_text(message, self.executor.queries, question)
            if incomplete:
                message += "\n\nParte da consulta ficou sem resultado. Confira as etapas abaixo."
        else:
            error = selection_error or self.executor.query_error
            if sources and EXACT.search(question):
                error = error or "A consulta exata ao acervo ficou sem resultado."
            if error or not generated:
                guidance = "Ao falar do PrevIA, use os fatos disponíveis, sem inventar resultados."
                if error:
                    guidance += f" A consulta retornou este estado: {error}"
                if sources:
                    guidance += " Cite as fontes pelo número: " + json.dumps(
                        [{"ref": f"[{i}]", "text": item["text"]} for i, item in enumerate(sources, 1)],
                        ensure_ascii=False,
                    )
                try:
                    generated = await generate_text(
                        self.ollama, history, model, think, self.activity, guidance=guidance
                    )
                except httpx.HTTPError:
                    if not error:
                        raise
                    self.activity.add("model_error", "Modelo indisponível")
                    generated = error
                else:
                    used_model = model
            message = generated
        self.activity.add(
            "formatting",
            "Organizando a resposta e os dados"
            if self.executor.queries
            else "Organizando a resposta",
        )
        self.activity.add("completed", "Concluída")
        return {
            "model": used_model,
            "thinking": bool(think and used_model),
            "queries": self.executor.queries,
            "views": views,
            "events": self.activity.events,
            "sources": sources,
            "source_charts": self.executor.source_charts if charts_allowed(question) else [],
            "context": query_context(self.executor.queries, sources),
            "message": message,
        }


async def run_chat(
    history: list[dict],
    think: bool = False,
    *,
    context: ConversationContext | None = None,
    notify: Notifier | None = None,
    mode: str = "auto",
) -> dict:
    activity = Activity(notify)
    activity.add("received", "Pergunta recebida")
    if error := conversation_error(history):
        activity.add("validation_error", "Solicitação recusada na validação")
        return text_result(error, activity)
    activity.add("validated", "Solicitação validada")
    history = [
        item for item in history
        if item["role"] != "user" or prompt_error(item["content"]) is None
    ]
    question = question_text(history[-1]["content"])
    pending_points = point_request(history)
    model = selected_model(think)
    archive_access = asks_archive_access(question) or (
        MCP_RETRY.match(question) and pending_points is None
    )
    needs_data = (
        pending_points or wants_data(question, context) or check_region(question, context)
        or NEXT_PAGE.fullmatch(question)
        or (context and CONTEXTUAL.match(question))
        or COUNTRIES.fullmatch(question)
        or FORECAST_MODELS.search(question)
        or RAG_REQUEST.search(question)
    )
    if mode == "chat" or archive_access or not needs_data:
        activity.add("step_done", "Atividade identificada", stage="intenção", status="done", detail="Conversa")
        guidance = (
            "Quando perguntarem sobre o PrevIA, o acervo Parquet contém detecções históricas "
            "por satélite, com datas, coordenadas e sensores."
        )
        if mode == "chat":
            guidance += " Neste modo, as ferramentas estão desativadas. Consultas ao acervo exigem o modo automático."
        greeting = re.fullmatch(r"(?:oi|ola|bom dia|boa tarde|boa noite|obrigad[oa]|valeu)", question)
        if not (needs_data or archive_access or greeting or RAG_TOPIC.search(question)):
            history = [{
                "role": "user",
                "content": (
                    "Escreva uma orientação breve para alguém que perguntou sobre outro assunto. "
                    "Informe que o PrevIA atende exclusivamente métricas de focos de incêndio "
                    "e sugira uma consulta que a pessoa possa fazer."
                ),
            }]
        async with ollama_client(timeout=55) as ollama:
            message = await generate_text(
                ollama, history, model, think, activity, guidance=guidance
            )
        return text_result(message, activity, model, think)
    async with connections() as (session, ollama):
        return await Pipeline(session, ollama, activity).run(
            history, model, think, context
        )
