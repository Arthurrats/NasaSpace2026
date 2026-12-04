import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..data.specialized import STATISTIC_VIEWS
from .intent import wants_points
from .query_plan import plain

VIEWS = {
    "pontos_maior_frp": ("Pontos com maior potência radiativa", ("table",)),
    "comparar_multiplos_recortes": ("Comparação de recortes", ("table", "bars")),
    **STATISTIC_VIEWS,
    "listar_paises": ("Países do acervo", ("table",)),
    "consultar_deteccoes": ("Registros de detecção", ("table",)),
    "resumir_deteccoes": ("Indicadores observados", ("metrics", "bars")),
    "consultar_serie": ("Evolução das detecções", ("trend", "table")),
    "analisar_atividade": ("Calendário de atividade", ("trend", "table")),
    "consultar_frp": ("Potência radiativa do fogo", ("metrics", "bars")),
    "comparar_recortes": ("Comparação de recortes", ("table", "bars")),
    "consultar_setores": ("Setores do país", ("bars", "table")),
    "listar_modelos_previsao": ("Modelos de previsão", ("table",)),
    "consultar_previsao": ("Projeção exploratória", ("trend", "table")),
}
TEXT_ONLY = re.compile(
    r"\b(?:so|apenas|somente) (?:em )?(?:texto|por escrito)\b|\bsem visualizac"
)
VIEW_ONLY = re.compile(
    r"\b(?:so|apenas|somente) (?:o |a |um |uma )?(?:grafico|tabela|visualizacao)\b|\bsem (?:texto|explicacao)\b"
)
CHART = re.compile(r"\b(?:grafico|grafica|visualizacao|em barras)\b")
TABLE = re.compile(r"\btabela\b")
NO_CHART = re.compile(
    r"\bsem graficos?\b|\b(?:so|apenas|somente) (?:a |uma )?tabela\b"
)


def charts_allowed(question: str) -> bool:
    question = plain(question)
    return not (TEXT_ONLY.search(question) or NO_CHART.search(question))

NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
THOUSANDS = re.compile(r"\d{1,3}(?:\.\d{3})+")
ENERGY_UNIT = re.compile(r"\bmw\s*[h·×]", re.IGNORECASE)


class ViewChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: int = Field(ge=1)
    component: Literal["metrics", "bars", "trend", "table"]


class Presentation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(max_length=1600)
    views: list[ViewChoice] = Field(max_length=6)


def available_components(query: dict) -> tuple[str, ...]:
    _, components = VIEWS[query["tool"]]
    if query["tool"] == "resumir_deteccoes" and not any(
        key.startswith("by_") for key in query["data"]
    ):
        return ("metrics",)
    return components


def compact_data(data: dict) -> dict:
    return {
        key: value[:12] if isinstance(value, list) else value
        for key, value in data.items()
        if key not in {"meta", "chart", "charts"}
    }


def presentation_data(queries: list[dict]) -> list[dict]:
    return [
        {
            "source": source,
            "title": VIEWS[query["tool"]][0],
            "components": available_components(query),
            "data": compact_data(query["data"]),
        }
        for source, query in enumerate(queries, start=1)
    ]


def numbers_in(text: str) -> set[Decimal]:
    values = set()
    for token in NUMBER.findall(text):
        if token.count(",") == 1:
            values.add(Decimal(token.replace(".", "").replace(",", ".")))
        elif "," not in token:
            if THOUSANDS.fullmatch(token):
                values.add(Decimal(token.replace(".", "")))
            if token.count(".") <= 1:
                values.add(Decimal(token))
    return values


def data_numbers(value) -> set[Decimal]:
    if isinstance(value, dict):
        return data_numbers(list(value.values()))
    if isinstance(value, list):
        return set().union(*(data_numbers(item) for item in value))
    if isinstance(value, str):
        return numbers_in(value)
    if type(value) in {int, float}:
        number = Decimal(str(value))
        if number.is_finite():
            return {number, round(number, 2)}
    return set()


def is_grounded(message: str, queries: list[dict]) -> bool:
    values = data_numbers([query["data"] for query in queries])
    return all(numbers_in(token) & values for token in NUMBER.findall(message))


def chart_views(
    selected: dict[int, str], queries: list[dict], question: str, adaptive: bool
) -> list[dict]:
    views = [
        {
            "source": source,
            "title": VIEWS[queries[source - 1]["tool"]][0],
            "component": component,
        }
        for source, component in selected.items()
    ]
    top = re.search(
        r"\btop\s*(\d{1,2})\b|\b(\d{1,2}) (?:maiores|primeiros)\b", question
    )
    show_all = re.search(r"\b(?:todos|todas|completo|completa|sem limite)\b", question)
    for view in views:
        query = queries[view["source"] - 1]
        if (
            view["component"] == "bars"
            and query["arguments"].get("group_by") == "country"
        ):
            view["title"] = "Detecções por país"
        if (
            view["component"] == "bars"
            and query["tool"]
            in {
                "resumir_deteccoes",
                "consultar_setores",
            }
            and (top or (not show_all and not query["data"].get("charts")))
        ):
            view["limit"] = max(1, min(25, int(top[1] or top[2]))) if top else 5
    trends = [
        view
        for view in views
        if view["component"] == "trend"
        and queries[view["source"] - 1]["tool"] == "consultar_serie"
    ]
    if adaptive and len(trends) == 2:
        first, second = trends
        a, b = (queries[view["source"] - 1]["data"] for view in trends)
        dates = lambda series: [
            (row.get("start_date"), row.get("end_date")) for row in series["data"]
        ]
        if a["data"] and a["period"] == b["period"] and dates(a) == dates(b):
            first.update(title="Evolução por recorte", reference=second["source"])
            views = [
                view
                for view in views
                if view is not second
                and queries[view["source"] - 1]["tool"] != "comparar_recortes"
            ]
    return views[:2] if adaptive else views


def select_presentation(
    decision: Presentation | None,
    question: str,
    queries: list[dict],
    *,
    adaptive: bool = False,
) -> tuple[str, list[dict]]:
    question = plain(question)
    chart = bool(CHART.search(question))
    table = bool(TABLE.search(question))
    only_text = bool(TEXT_ONLY.search(question))
    only_view = bool(VIEW_ONLY.search(question)) and not only_text
    selected = {}
    for view in decision.views if decision else ():
        if view.source <= len(queries) and view.component in available_components(
            queries[view.source - 1]
        ):
            selected[view.source] = view.component
    if only_text:
        selected.clear()
    elif wants_points(question) and any(
        query["tool"] == "consultar_deteccoes" for query in queries
    ):
        for source, query in enumerate(queries, start=1):
            if query["tool"] == "consultar_deteccoes":
                selected.setdefault(source, "table")
    elif only_view or chart or table:
        preferred = ("table",) if table else ("bars", "trend")
        for source, query in enumerate(queries, start=1):
            for component in available_components(query):
                if component in preferred:
                    if selected.get(source) not in preferred:
                        selected[source] = component
                    break
    elif decision is None:
        for source, query in enumerate(queries, start=1):
            components = available_components(query)
            if query["tool"] == "resumir_deteccoes" and components == ("metrics",):
                continue
            selected[source] = next(
                (key for key in components if key != "metrics"), components[0]
            )
    if not only_text:
        for source, query in enumerate(queries, 1):
            if query["tool"] == "pontos_maior_frp":
                selected.setdefault(source, "table")

    if (
        adaptive
        and not only_text
        and not table
        and re.search(
            r"\b(?:evolucao|serie|mensal|semanal|diari[ao]|por (?:dia|semana|mes)|mes a mes)\b",
            question,
        )
    ):
        selected = {
            **{
                source: "trend"
                for source, query in enumerate(queries, 1)
                if query["tool"] == "consultar_serie"
            },
            **{
                source: component
                for source, component in selected.items()
                if queries[source - 1]["tool"] != "consultar_serie"
            },
        }

    if (
        adaptive
        and not only_text
        and not table
        and re.search(r"\b(?:ranking|top|maiores)\b", question)
    ):
        for source, query in enumerate(queries, 1):
            if query["tool"] == "resumir_deteccoes" and "bars" in available_components(
                query
            ):
                selected[source] = "bars"

    message = decision.message.strip() if decision else ""
    if message and (ENERGY_UNIT.search(message) or not is_grounded(message, queries)):
        message = ""
    if only_view and selected:
        message = ""
    views = chart_views(selected, queries, question, adaptive)
    if charts_allowed(question):
        represented = {source for view in views for source in (view["source"], view.get("reference"))}
        for source, query in enumerate(queries, 1):
            if source not in represented and query["data"].get("charts"):
                views.append({"source": source, "title": VIEWS[query["tool"]][0], "component": "chart"})
    else:
        views = [
            {**view, "show_charts": False}
            for view in views if not only_text and view["component"] in {"metrics", "table"}
        ]
    if re.search(r"\b3d\b|\btridimensional\b", question) and charts_allowed(question):
        for view in views:
            view["chart_format"] = "3d"
    return message, views
