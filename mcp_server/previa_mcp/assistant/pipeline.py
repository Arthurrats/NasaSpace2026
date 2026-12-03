import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import ValidationError

from ..ollama import ollama_client
from ..rag.index import rag_enabled
from .activity import Activity, Notifier, visible_parameters
from .intent import (
    CURRENT,
    POINT_FOLLOWUP,
    asks_archive_access,
    check_region,
    points_plan,
    question_text,
    regional_plan,
    wants_data,
    wants_points,
)
from .planning import (
    EXPLORATORY_OPERATIONS,
    TOOLS,
    Work,
    WorkPlan,
    build_work,
    execute_work,
    goals,
    wants_exploration,
)
from .presentation import (
    VIEWS,
    Presentation,
    format_count,
    presentation_data,
    select_presentation,
    workflow_summary,
)
from .query_plan import (
    NEXT_PAGE,
    country_ids,
    followup_plan,
    plan_query,
)
from .query_types import ConversationContext, query_context
from .retrieval import EXACT, RAG_REQUEST, grounded_text, retrieval_filters

RESPONSE_LANGUAGE = "Write the final answer only in Brazilian Portuguese (pt-BR), regardless of the language of the question."
SYSTEM = (
    "You are the assistant for the PrevIA observatory. Use tools to obtain observed satellite "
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
    "Present historical satellite detections from the PrevIA archive. Use only facts from the "
    "provided data. total_detections counts the whole scope, while peak_day covers just one day. "
    "Choose text, a visualization, or both. For a simple count, use text and leave views empty. "
    "Prefer bars for categories, trend for time series, and table for individual records when "
    "available. If the user wants only a chart or table, leave message empty. If they ask for an "
    "explanation and a chart, write the explanation in message and include the chart in views. "
    "Each view must use a compatible source and component from the supplied list. Mention the "
    "location and period when available. Use plain text without code or Markdown. "
    + RESPONSE_LANGUAGE
)
PLAN_PROMPT = (
    "Plan the steps needed to answer the latest question about the PrevIA archive. Use the "
    "question, prior messages, and identified scopes. Return steps with operation and target. "
    "Use each suggested operation once. Use compare to compare scopes, ranking for rankings, "
    "and series for changes over time. Use scope for the general scope and each, first, or second "
    "when there are two explicit scopes. Use leader only after a comparison or ranking when the "
    "user asks to analyze the leading result. Order the steps by the request and dependencies."
)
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
CONVERSATION = (
    "You are the PrevIA assistant and can also discuss general topics. Answer naturally and directly. "
    "Use previous messages to resolve references. PrevIA can query its historical archive with tools "
    "in automatic mode. For this response, use only the provided context. For news, today's weather, "
    "or other current conditions, explain that you do not have live data and ask which aspect "
    "interests the user if the request is vague. The PrevIA archive contains historical satellite "
    "detections of heat spots. In PrevIA, FRP stands for fire radiative power in megawatts (MW). "
    + RESPONSE_LANGUAGE
)
CONVERSATION_EXAMPLES = (
    {"role": "user", "content": "Where is Mexico City?"},
    {"role": "assistant", "content": "A Cidade do México fica no México."},
    {"role": "user", "content": "How do rainbows form?"},
    {
        "role": "assistant",
        "content": "O arco-íris se forma quando a luz passa pelas gotas de água e se separa em várias cores.",
    },
)
CONTEXTUAL = re.compile(
    r"^(?:e (?:no|na|em|com|para) |(?:mostre|faca|gere) (?:um |o )?(?:grafico|serie))"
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
    ollama, model, think, messages, tools, *, response_format=None
) -> dict:
    payload = chat_payload(model, think, messages, tools)
    if response_format:
        payload["format"] = response_format
        if not think:
            payload["options"]["num_predict"] = 340
    response = await ollama.post("chat", json=payload)
    response.raise_for_status()
    return response.json()["message"]


def text_result(
    text: str, activity: Activity, model: str | None = None, think: bool = False
) -> dict:
    activity.add("completed", "Resposta pronta")
    return {
        "model": model,
        "thinking": think,
        "queries": [],
        "views": [],
        "sources": [],
        "events": activity.events,
        "message": text[:4000]
        or "A resposta ficou incompleta. Pode tentar enviar a pergunta de novo?",
    }


async def streamed_text(ollama, model, think, messages, activity: Activity) -> str:
    chunks = []
    async with ollama.stream(
        "POST", "chat", json=chat_payload(model, think, messages, [], stream=True)
    ) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            if not line:
                continue
            event = json.loads(line)
            if "error" in event:
                raise RuntimeError("O Ollama interrompeu a geração da resposta.")
            chunk = event.get("message", {}).get("content", "")
            if chunk:
                chunks.append(chunk)
                activity.text(chunk)
    return "".join(chunks).strip()


async def conversation(ollama, history, model, think, activity: Activity) -> dict:
    activity.add(
        "model", "Respondendo em linguagem natural", model=model, thinking=think
    )
    instructions = CONVERSATION
    if think:
        instructions += (
            " Reason briefly, only as much as needed to answer the question."
        )
    messages = [
        {"role": "system", "content": instructions},
        *CONVERSATION_EXAMPLES,
        *require_portuguese(history),
    ]
    text = await streamed_text(ollama, model, think, messages, activity)
    if not text and think:
        model = selected_model(False)
        activity.add(
            "model", "Concluindo a resposta no modo direto", model=model, thinking=False
        )
        think = False
        text = await streamed_text(ollama, model, think, messages, activity)
    return text_result(text, activity, model, think)


def regional_overview(data: dict, name: str) -> str:
    year = data["filters"]["start_date"][:4]
    total = data["total_detections"]
    observations = format_count(total)
    message = f"Se você está perguntando sobre focos de calor, {name} teve {observations} por satélite no acervo histórico de {year} do PrevIA."
    if peak := data.get("peak_day"):
        date = "/".join(reversed(peak["date"].split("-")))
        message += f" O dia com mais registros foi {date}."
    return (
        message + " Quer ver a evolução por mês ou saber sobre outro assunto no estado?"
    )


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
        self.queries: list[dict[str, Any]] = []
        self.activity = activity or Activity()
        self.countries: dict[str, str] | None = None
        self.states: dict | None = None

    async def lookup_countries(self) -> dict[str, str]:
        if self.countries is None:
            self.activity.add(
                "tool_start",
                "Validando os países do recorte",
                tool="listar_paises",
                method="GET",
            )
            self.countries = await country_ids(self.session)
            self.activity.add(
                "tool_done" if self.countries else "tool_error",
                "Catálogo de países recebido"
                if self.countries
                else "Catálogo de países indisponível",
                tool="listar_paises",
            )
        return self.countries

    async def lookup_states(self) -> dict:
        if self.states is None:
            self.activity.add(
                "tool_start",
                "Verificando as unidades federativas",
                tool="listar_estados",
                method="GET",
            )
            result = await self.session.call_tool("listar_estados")
            self.states = result.structuredContent or {} if not result.isError else {}
            self.activity.add(
                "tool_done" if self.states else "tool_error",
                "Unidades federativas verificadas"
                if self.states
                else "Catálogo de unidades federativas indisponível",
                tool="listar_estados",
            )
        return self.states

    async def choose_plan(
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
        instructions = PLAN_PROMPT
        if work.exploratory:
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
            candidate = WorkPlan.model_validate_json(response.get("content") or "")
            if not work.validate(candidate):
                candidate = work.plan
        except (TimeoutError, httpx.HTTPError, ValidationError):
            candidate = work.plan
        steps = [step.operation for step in candidate.steps]
        labels = [
            "Ranking de detecções" if step == "ranking" else VIEWS[TOOLS[step]][0]
            for step in steps
        ]
        self.activity.add(
            "plan_ready",
            "Plano de consultas · " + " → ".join(labels),
            steps=steps,
            model=model if candidate is not work.plan else None,
        )
        return candidate

    async def query(self, name: str, arguments: dict) -> dict:
        if len(self.queries) >= 6:
            return {"error": "Limite de consultas atingido."}
        for source, query in enumerate(self.queries, start=1):
            if (query["tool"], query["arguments"]) == (name, arguments):
                return self.tool_content(source)
        label = VIEWS[name][0]
        self.activity.add(
            "tool_start",
            f"Consultando {label.lower()}",
            tool=name,
            method="GET",
            parameters=visible_parameters(arguments),
        )
        result = await self.session.call_tool(name, arguments)
        if result.isError:
            self.activity.add(
                "tool_error",
                "A ferramenta recusou a consulta. Confira os parâmetros.",
                tool=name,
            )
            return {"error": "Consulta recusada. Confira os filtros da ferramenta."}
        if not isinstance(result.structuredContent, dict):
            self.activity.add(
                "tool_error",
                "A ferramenta devolveu dados em formato inválido.",
                tool=name,
            )
            return {"error": "Resposta de dados inválida."}
        self.queries.append(
            {"tool": name, "arguments": arguments, "data": result.structuredContent}
        )
        self.activity.add("tool_done", f"Dados recebidos de {label.lower()}", tool=name)
        return self.tool_content(len(self.queries))

    async def retrieve(self, question: str) -> list[dict]:
        filters = await retrieval_filters(question, self.lookup_countries)
        self.activity.add(
            "rag_start",
            "Buscando trechos no índice vetorial",
            tool="buscar_no_acervo",
            parameters=visible_parameters(filters),
        )
        result = await self.session.call_tool(
            "buscar_no_acervo", {"query": question, **filters}
        )
        data = result.structuredContent or {}
        matches = data.get("matches", [])
        if result.isError or data.get("status") != "ready":
            label = "O índice vetorial ainda não está disponível."
            if data.get("status") == "stale":
                label = "O acervo mudou e precisa ser reindexado."
            self.activity.add("rag_error", label, tool="buscar_no_acervo")
            return []
        label = (
            f"Trechos do acervo encontrados: {len(matches)}"
            if matches
            else "Nenhum trecho para o recorte."
        )
        self.activity.add("tool_done", label, tool="buscar_no_acervo")
        return matches

    def tool_content(self, source: int) -> dict:
        query = self.queries[source - 1]
        return {
            "source": source,
            "components": VIEWS[query["tool"]][1],
            "data": query["data"],
        }

    async def present(
        self,
        history: list[dict],
        model: str,
        think: bool,
        fallback: str,
        region: str | None,
        adaptive: bool = False,
    ) -> tuple[str, list[dict], bool]:
        self.activity.add(
            "model", "Escolhendo como apresentar os dados", model=model, thinking=think
        )
        data = json.dumps(presentation_data(self.queries), ensure_ascii=False)
        messages = [
            {"role": "system", "content": f"{PRESENTATION_PROMPT}\nData: {data}"},
            *require_portuguese(
                [item for item in history if item["role"] == "user"][-3:]
            ),
        ]
        decision = None
        try:
            response = await complete(
                self.ollama,
                model,
                think,
                messages,
                [],
                response_format=Presentation.model_json_schema(),
            )
            decision = Presentation.model_validate_json(response.get("content") or "")
        except (httpx.HTTPError, ValidationError):
            self.activity.add("model_error", "Apresentando os dados recuperados")
        message, views = select_presentation(
            decision,
            history[-1]["content"],
            self.queries,
            fallback,
            region=region,
            adaptive=adaptive,
        )
        return message, views, decision is not None

    async def run(
        self,
        history: list[dict],
        model: str,
        think: bool,
        context: ConversationContext | None = None,
    ) -> dict:
        question = question_text(history[-1]["content"])
        fire_points = wants_points(question)
        data_request = wants_data(question)
        operations = goals(question, context) if data_request or context else []
        exploratory = not operations and wants_exploration(
            question, data_request, context
        )
        current = bool(CURRENT.search(question))
        self.activity.add(
            "analyzing", "Interpretando a pergunta e identificando o recorte"
        )
        planned = None
        selection_error = None
        region = None
        if (
            current
            and not fire_points
            and (
                wants_data(question)
                or re.search(
                    r"^como (?:esta|ta|anda|vai) |\b(?:clima|noticias|temperatura)\b",
                    question,
                )
            )
        ):
            return text_result(
                "O PrevIA tem registros históricos de focos de calor. Você quer consultar esses registros ou saber sobre clima, notícias ou outro assunto de hoje?",
                self.activity,
            )
        if NEXT_PAGE.fullmatch(question):
            if not context or context.has_more is None:
                selection_error = (
                    "Faça uma consulta paginada antes de pedir a próxima página."
                )
            elif not context.has_more:
                selection_error = "Você já está na última página desse recorte."
        if not selection_error and context:
            self.activity.add("context", "Verificando o recorte da conversa")
            planned = await followup_plan(self.lookup_countries, question, context)
            if planned:
                self.activity.add(
                    "context",
                    "Recorte anterior reaproveitado com os novos filtros",
                    parameters=visible_parameters(planned[1]),
                )
        if not planned and not selection_error:
            planned = await plan_query(self.lookup_countries, history[-1]["content"])
        if (
            not planned
            and not selection_error
            and check_region(question, context)
            and (catalog := await self.lookup_states())
        ):
            if fire_points:
                planned = await points_plan(
                    self.lookup_countries, history, catalog, context
                )
                if planned and POINT_FOLLOWUP.fullmatch(question):
                    self.activity.add(
                        "context",
                        "Local da conversa reaproveitado para buscar os pontos",
                        parameters=visible_parameters(planned[1]),
                    )
                if not planned and POINT_FOLLOWUP.fullmatch(question):
                    return text_result(
                        "De qual estado ou país você quer ver os pontos de detecção do acervo?",
                        self.activity,
                    )
            if not planned:
                planned, region = regional_plan(
                    history[-1]["content"], catalog, context
                )
        if (
            not planned
            and not selection_error
            and not operations
            and not exploratory
            and not wants_data(question)
            and not (context and CONTEXTUAL.match(question))
        ):
            return await conversation(self.ollama, history, model, think, self.activity)
        sources = []
        if (
            not planned
            and not selection_error
            and RAG_REQUEST.search(question)
            and rag_enabled()
        ):
            sources = await self.retrieve(history[-1]["content"])
        semantic = bool(sources and RAG_REQUEST.search(question))
        work = None
        incomplete = False
        if (
            (exploratory or (operations and (len(operations) > 1 or not planned)))
            and not selection_error
            and not current
            and not RAG_REQUEST.search(question)
        ):
            catalog = await self.lookup_states()
            countries = await self.lookup_countries()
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
            if work:
                plan = await self.choose_plan(work, history, model, think)
                incomplete = await execute_work(
                    work, plan, self.query, countries, self.activity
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
            if not planned and not work and not semantic and not selection_error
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
        if planned and not work:
            name, arguments = planned
            result = await self.query(name, arguments)
            selection_error = result.get("error")
        used_model = None
        final_text = ""
        for step in range(0 if selection_error or planned or work else 4):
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
                if self.queries or sources:
                    self.activity.add(
                        "model_error",
                        "O Ollama ficou indisponível. Os dados recuperados serão exibidos.",
                    )
                    break
                raise
            used_model = model
            calls = (message.get("tool_calls") or [])[:3]
            if not calls:
                final_text = message.get("content", "").strip()
                break
            message["tool_calls"] = calls
            messages.append(message)
            for call in calls:
                function = call.get("function", {})
                name = function.get("name")
                arguments = function.get("arguments", {})
                if not isinstance(name, str) or not isinstance(arguments, dict):
                    content = {"error": "Formato de chamada inválido."}
                elif name in tools:
                    content = await self.query(
                        name,
                        {
                            key: value
                            for key, value in arguments.items()
                            if value is not None
                        },
                    )
                else:
                    content = {"error": "Ferramenta indisponível."}
                messages.append(
                    {
                        "role": "tool",
                        "tool_name": name if isinstance(name, str) else "",
                        "content": json.dumps(content, ensure_ascii=False),
                    }
                )
        message = "Posso consultar os focos de calor do acervo. Qual lugar, período ou indicador você quer ver?"
        if selection_error:
            message = selection_error
        elif final_text.endswith("?") and not self.queries:
            message = final_text[:500]
        if sources and not self.queries:
            if semantic or not EXACT.search(question):
                message = (
                    grounded_text(final_text, sources) or f"{sources[0]['text']} [1]"
                )
            else:
                message = "A consulta exata não foi concluída. Os trechos relacionados estão nas fontes do acervo."
        views = []
        if self.queries:
            message = "Consultei os dados históricos do recorte solicitado."
            if work:
                message = workflow_summary(self.queries) or message
        records = (
            len(self.queries) == 1 and self.queries[0]["tool"] == "consultar_deteccoes"
        )
        if records:
            data = self.queries[0]["data"]
            total = data["pagination"]["total"]
            message = f"O acervo histórico registra {format_count(total)} no recorte consultado."
            if data["data"] and data["pagination"]["offset"] == 0:
                latest = "/".join(reversed(data["data"][0]["date"].split("-")))
                message += f" Os registros mais recentes desse recorte são de {latest}."
        if len(self.queries) == 1 and self.queries[0]["tool"] == "resumir_deteccoes":
            total = self.queries[0]["data"]["total_detections"]
            message = f"{format_count(total)} no recorte consultado."
            if region:
                message = regional_overview(self.queries[0]["data"], region)
        if self.queries:
            observed_message, views, presented = await self.present(
                history, model, think, message, region, adaptive=work is not None
            )
            if presented:
                used_model = model
            if not (
                fire_points and records and (current or observed_message or not views)
            ):
                message = observed_message
        if incomplete:
            message = (
                message
                + " Parte das etapas ficou sem resultado. Confira a atividade da consulta."
            ).strip()
        self.activity.add(
            "formatting",
            "Organizando a resposta e os dados"
            if self.queries
            else "Organizando a resposta",
        )
        self.activity.add("completed", "Resposta pronta")
        return {
            "model": used_model,
            "thinking": bool(think and used_model),
            "queries": self.queries,
            "views": views,
            "events": self.activity.events,
            "sources": sources,
            "context": query_context(self.queries, sources),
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
    question = question_text(history[-1]["content"])
    if asks_archive_access(question) or (mode == "chat" and wants_data(question)):
        message = "Sim. O PrevIA consulta o acervo Parquet de detecções históricas por satélite e pode mostrar datas, coordenadas e sensores."
        if mode == "chat":
            message = "O PrevIA consulta o acervo histórico no modo automático. Desative Só bate-papo para buscar os dados nesta conversa."
        return text_result(message, activity)
    model = selected_model(think)
    if mode == "chat":
        async with ollama_client(timeout=55) as ollama:
            return await conversation(ollama, history, model, think, activity)
    async with connections() as (session, ollama):
        return await Pipeline(session, ollama, activity).run(
            history, model, think, context
        )
