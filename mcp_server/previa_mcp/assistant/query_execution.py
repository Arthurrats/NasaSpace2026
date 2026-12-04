import asyncio
import re
from collections.abc import Awaitable, Callable

from mcp import ClientSession
from mcp.types import TextContent

from ..data.filters import Scope
from ..data.specialized import BREAKDOWNS, SERIES, STATISTIC_VIEWS
from .activity import Activity, describe_result, describe_scope, visible_parameters
from .planning import TOOLS, Operation, Work, WorkPlan, arguments, scope_for
from .presentation import VIEWS
from .query_plan import country_ids
from .retrieval import retrieval_filters


DATA_TOOLS = {
    "consultar_deteccoes": ("requisitar_deteccoes", {"limit": 5}),
    "resumir_deteccoes": ("calcular_indicadores", {}),
    "consultar_serie": ("preparar_grafico", {}),
}
QUERY_ANNOUNCEMENTS = {
    "comparar_recortes": "Vou buscar as detecções de cada recorte para comparar os resultados.",
    "comparar_multiplos_recortes": "Vou buscar as detecções de cada recorte para comparar os resultados.",
    "pontos_maior_frp": "Vou buscar os pontos com maior potência radiativa dentro do período e da área definidos.",
    "consultar_deteccoes": "Vou buscar os registros de detecção com os filtros conferidos.",
    "consultar_previsao": "Vou buscar o histórico do recorte para calcular a projeção.",
}
PUBLIC_QUERY_ERRORS = re.compile(
    r"O acervo de detecções consultável cobre \d{4}\. Escolha datas desse ano\."
    r"|País indisponível no acervo\. Use listar_paises para ver os identificadores\."
    r"|O filtro de UF exige um recorte no Brasil\."
    r"|UF indisponível no acervo\. Use listar_estados para ver as siglas\."
    r"|A paginação do acervo mudou durante a consulta\. Tente novamente\."
)


class QueryExecutor:
    def __init__(self, session: ClientSession, activity: Activity):
        self.session = session
        self.activity = activity
        self.queries: list[dict] = []
        self.countries: dict[str, str] | None = None
        self.states: dict | None = None
        self.query_error: str | None = None
        self.statistics: list[str] = []
        self.source_charts: list[dict] = []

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

    async def query(self, name: str, arguments: dict) -> dict:
        for source, query in enumerate(self.queries, start=1):
            if (query["tool"], query["arguments"]) == (name, arguments):
                return self.tool_content(source)
        if len(self.queries) >= 6:
            return {"error": "Limite de consultas atingido."}
        tool_name, params = name, dict(arguments)
        if name == "estatisticas_deteccoes" and self.statistics:
            params["statistics"] = self.statistics
        if name in DATA_TOOLS:
            tool_name, defaults = DATA_TOOLS[name]
            scope = {
                key: value for key, value in arguments.items() if key in Scope.model_fields
            }
            params = {
                **defaults,
                **{key: value for key, value in arguments.items() if key not in scope},
            }
            params["recorte"] = scope
        label = VIEWS[name][0]
        if name == "resumir_deteccoes" and (group := params.get("group_by")) in BREAKDOWNS:
            tool_name, label = BREAKDOWNS[group]
            params = {"recorte": params["recorte"]}
        if (
            name == "consultar_serie"
            and (period := params.get("period", "month")) in SERIES
            and set(params) <= {"recorte", "period"}
        ):
            tool_name, label = SERIES[period]
            params = {"recorte": params["recorte"]}
        filter_error = await self.prepare_filters(name, params)
        if filter_error is not None:
            return filter_error
        processing = name in STATISTIC_VIEWS or name in {
            "resumir_deteccoes", "comparar_recortes", "comparar_multiplos_recortes", "consultar_frp", "consultar_previsao",
            "analisar_atividade", "consultar_setores",
        }
        chart_data = name == "consultar_serie"
        reports_progress = name in STATISTIC_VIEWS or name in {
            "resumir_deteccoes", "comparar_recortes", "comparar_multiplos_recortes", "consultar_frp", "consultar_previsao",
        }
        stage = "processamento" if processing and not reports_progress else "consulta"
        self.activity.add(
            "tool_start",
            f"{'Calculando' if stage == 'processamento' else 'Buscando dados para'} {label.lower()}",
            stage=stage,
            status="running",
            tool=tool_name,
            method="GET",
            parameters=visible_parameters(arguments),
            narration=QUERY_ANNOUNCEMENTS.get(name, f"Vou consultar o acervo para obter {label.lower()}."),
        )

        async def on_progress(progress, total, message):
            nonlocal stage
            if stage != "consulta":
                return
            self.activity.add(
                "tool_done", "Dados consultados", tool=tool_name, stage="consulta",
                status="done", detail=message,
            )
            stage = "processamento"
            processing_label = (
                "Preparando as estimativas da previsão" if name == "consultar_previsao"
                else f"Calculando {label.lower()}"
            )
            self.activity.add(
                "tool_start", processing_label, tool=tool_name,
                stage=stage, status="running",
                narration=(
                    "Vou organizar as estimativas da previsão a partir da série observada."
                    if name == "consultar_previsao"
                    else f"Vou processar os dados para obter {label.lower()}."
                ),
            )

        if reports_progress:
            result = await self.session.call_tool(tool_name, params, progress_callback=on_progress)
        else:
            result = await self.session.call_tool(tool_name, params)
        if result.isError:
            return self.report_query_error(result, tool_name, stage)
        if not isinstance(result.structuredContent, dict):
            return self.report_query_error(result, tool_name, stage, "Resposta de dados inválida.")
        data = result.structuredContent
        if reports_progress and stage == "consulta":
            intervals = data.get("intervals")
            detail = (
                f"{intervals} intervalos consultados." if intervals is not None
                else "Dados do recorte consultados."
            )
            self.activity.add(
                "tool_done", "Dados consultados", tool=tool_name, stage=stage,
                status="done", detail=detail,
            )
            stage = "processamento"
        self.queries.append({"tool": name, "arguments": arguments, "data": data})
        self.activity.add(
            "tool_done", f"{label} recebido" if chart_data else f"{label} concluído",
            tool=tool_name, stage=stage, status="done", detail=describe_result(data),
        )
        return self.tool_content(len(self.queries))

    def report_query_error(self, result, tool: str, stage: str, message: str | None = None) -> dict:
        if message is None:
            message = "Consulta recusada. Confira os filtros da ferramenta."
            if result.content and isinstance(result.content[0], TextContent):
                if match := PUBLIC_QUERY_ERRORS.search(result.content[0].text):
                    message = match[0]
        self.query_error = message
        self.activity.add("tool_error", message, tool=tool, stage=stage, status="error", detail=message)
        return {"error": message}

    async def prepare_filters(self, name: str, params: dict) -> dict | None:
        if name in {"listar_paises", "listar_modelos_previsao"}:
            return None
        if name in {"consultar_previsao", "analisar_atividade"}:
            detail = describe_scope(params)
            if year := params.get("year"):
                detail += f" · Ano de referência {year}"
            if model := params.get("model"):
                detail += f" · Método {model}"
            if horizon := params.get("horizon"):
                detail += f" · Horizonte {horizon}"
            self.activity.add(
                "step_start", "Preparando os parâmetros do acervo",
                stage="filtros", status="running",
            )
            self.activity.add("step_done", "Parâmetros preparados", stage="filtros", status="done", detail=detail)
            return None
        if name == "comparar_multiplos_recortes":
            scopes = params.get("recortes", [])
            if not isinstance(scopes, list) or not 2 <= len(scopes) <= 5 or not all(isinstance(scope, dict) for scope in scopes):
                return {"error": "Informe de dois a cinco recortes para a comparação."}
            keys = tuple(range(len(scopes)))
            nested = True
        else:
            keys = ("primeiro", "segundo") if name == "comparar_recortes" else ("recorte",)
            nested = any(key in params for key in keys)
            scopes = (
                [params.get(key) or {} for key in keys] if nested else
                [{key: value for key, value in params.items() if key in Scope.model_fields}]
            )
        self.activity.add(
            "tool_start", "Preparando e validando os filtros",
            tool="filtrar_deteccoes", stage="filtros", status="running",
            narration=(
                "Vou validar os filtros de cada recorte antes de comparar os dados."
                if len(scopes) > 1 else "Vou conferir a área, o período e os demais filtros antes de consultar."
            ),
        )
        results = await asyncio.gather(*(
            self.session.call_tool("filtrar_deteccoes", {"recorte": scope}) for scope in scopes
        ))
        normalized = []
        for key, result in zip(keys, results):
            if result.isError:
                return self.report_query_error(result, "filtrar_deteccoes", "filtros")
            filters = (result.structuredContent or {}).get("filters")
            if not isinstance(filters, dict):
                return self.report_query_error(result, "filtrar_deteccoes", "filtros", "Filtros inválidos.")
            normalized.append(filters)
            if isinstance(key, int):
                continue
            if nested:
                params[key] = filters
            else:
                params.update(filters)
        if name == "comparar_multiplos_recortes":
            params["recortes"] = normalized
        self.activity.add(
            "step_done", "Filtros validados", tool="filtrar_deteccoes", stage="filtros",
            status="done", detail=" / ".join(describe_scope(filters) for filters in normalized),
        )
        return None

    async def retrieve(self, question: str) -> list[dict]:
        filters = await retrieval_filters(question, self.lookup_countries)
        self.activity.add(
            "rag_start",
            "Buscando trechos no índice vetorial",
            tool="buscar_no_acervo",
            stage="consulta", status="running",
            narration="Vou buscar no índice do acervo os trechos relacionados à sua pergunta.",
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
            self.activity.add("rag_error", label, tool="buscar_no_acervo", stage="consulta", status="error", detail=label)
            return []
        label = (
            f"Trechos do acervo encontrados: {len(matches)}"
            if matches
            else "Nenhum trecho para o recorte."
        )
        self.activity.add("tool_done", label, tool="buscar_no_acervo", stage="consulta", status="done", detail=label)
        self.source_charts = data.get("charts", [])
        return matches

    def tool_content(self, source: int) -> dict:
        query = self.queries[source - 1]
        return {
            "source": source,
            "components": VIEWS[query["tool"]][1],
            "data": query["data"],
        }


Query = Callable[[str, dict], Awaitable[dict]]


def leading_scope(
    work: Work, operation: Operation, data: dict, countries: dict[str, str]
) -> dict | None:
    if operation == "compare":
        metric = "total_frp_mw" if work.compare_by == "frp" else "total_detections"
        rows = [
            (row[metric], scope)
            for row, scope in zip(data.get("areas", []), work.scopes)
        ]
    elif work.grouping:
        key = work.grouping
        rows = []
        for row in data.get(f"by_{key}", []):
            value = plain(str(row["period" if key == "daynight" else key]))
            value = countries.get(value) if key == "country" else value
            if value and key in {"country", "sensor"}:
                rows.append((row["detections"], {key: value}))
    else:
        return None
    rows.sort(key=lambda row: row[0], reverse=True)
    if not rows or not rows[0][0] or (len(rows) > 1 and rows[0][0] == rows[1][0]):
        return None
    return rows[0][1]


async def execute_work(
    work: Work,
    plan: WorkPlan,
    query: Query,
    countries: dict[str, str],
    activity: Activity,
) -> bool:
    winner = None
    incomplete = False
    for step in plan.steps:
        if step.target == "leader":
            if winner is None:
                incomplete = True
                activity.add(
                    "plan_skip",
                    "Consulta seguinte sem um líder único no resultado anterior",
                )
                continue
            scopes = [winner]
            activity.add(
                "plan_dependency",
                "Recorte definido pelo resultado da etapa anterior",
                parameters=visible_parameters(winner),
                narration=f"Vou usar o recorte que ficou na frente. {describe_scope(winner)}.",
            )
        elif step.target == "each":
            scopes = work.scopes
        elif step.target in {"first", "second"}:
            scopes = [work.scopes[step.target == "second"]]
        else:
            scopes = [{}]
        for scope in scopes:
            if step.operation in {"forecast", "sectors"} and scope_for(
                work.filters, scope
            ).keys() & {"state", "region"}:
                incomplete = True
                activity.add(
                    "plan_skip",
                    "A ferramenta desta etapa atende recortes por país, sem filtro estadual",
                )
                continue
            result = await query(
                work.statistic if step.operation == "statistics"
                else "comparar_multiplos_recortes" if step.operation == "compare" and len(work.scopes) > 2
                else TOOLS[step.operation],
                arguments(work, step.operation, scope),
            )
            if step.operation == "statistics" and work.additional_statistics:
                extra = await query("estatisticas_deteccoes", {
                    "recorte": scope_for(work.filters, scope), "period": work.statistic_period,
                })
                incomplete |= "error" in extra
            incomplete |= "error" in result
            if (
                "data" in result
                and work.needs_leader
                and step.operation in {"ranking", "compare"}
            ):
                winner = leading_scope(work, step.operation, result["data"], countries)
    return incomplete
