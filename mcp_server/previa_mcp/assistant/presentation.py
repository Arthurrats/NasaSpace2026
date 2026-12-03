import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..data.calendar import MONTHS
from .intent import wants_points
from .query_plan import plain

VIEWS = {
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
    r"\b(?:so|apenas|somente) (?:em )?(?:texto|por escrito)\b|\bsem (?:grafico|visualizac|tabela)"
)
VIEW_ONLY = re.compile(
    r"\b(?:so|apenas|somente) (?:o |a |um |uma )?(?:grafico|tabela|visualizacao)\b|\bsem (?:texto|explicacao)\b"
)
CHART = re.compile(r"\b(?:grafico|grafica|visualizacao|em barras)\b")
TABLE = re.compile(r"\btabela\b")
MIXED = re.compile(
    r"\b(?:explique|comente|resuma|interprete|explicacao|analise|texto)\b"
)
COUNT = re.compile(r"\b(?:quantas|quantos|total|contagem)\b")
PEAK = re.compile(r"\b(?:pico|mais deteccoes|maior atividade)\b")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
THOUSANDS = re.compile(r"\d{1,3}(?:\.\d{3})+")
ZERO = re.compile(r"\b(?:nenhum[ao]?|zero|sem (?:registros|deteccoes))\b")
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
        if key != "meta"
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


def format_count(total: int) -> str:
    return f"{total:,}".replace(",", ".") + (
        " detecção" if total == 1 else " detecções"
    )


def series_peak(query: dict) -> tuple[int, str] | None:
    data = query["data"]
    if query["tool"] != "consultar_serie":
        return None
    if not data["data"]:
        return 0, "Não houve detecções nos períodos exibidos."
    row = max(data["data"], key=lambda item: item["detections"])
    start = row.get("start_date") or row["date"]
    year, month, day = start.split("-")
    if data["period"] == "month":
        name = "março" if month == "03" else MONTHS[int(month) - 1]
        label = f"{name} de {year}"
    else:
        label = f"{day}/{month}/{year}"
        if data["period"] == "week":
            label = f"a semana de {label}"
    scope = (
        "Nos períodos exibidos"
        if data["pagination"]["has_more"] or data["pagination"]["offset"]
        else "No recorte consultado"
    )
    total = row["detections"]
    if not total:
        return 0, f"{scope} não houve detecções."
    return total, f"{scope}, o pico foi em {label}, com {format_count(total)}."


def mentions_total(message: str, total: int) -> bool:
    return total in numbers_in(message) or (
        total == 0 and bool(ZERO.search(plain(message)))
    )


def scope_label(filters: dict) -> str:
    place = (
        filters.get("state_name") or filters.get("state") or filters.get("country", "")
    )
    sensor = filters.get("sensor")
    return " · ".join(
        value
        for value in (
            place.title() if place != "all" else "",
            sensor.upper() if sensor and sensor != "all" else "",
        )
        if value
    )


def workflow_summary(queries: list[dict]) -> str:
    facts = []
    for query in queries:
        tool, data = query["tool"], query["data"]
        label = scope_label(data.get("filters", {}))
        if tool == "comparar_recortes":
            values = [
                f"{scope_label(row['filters']) or f'Recorte {index}'} registrou {format_count(row['total_detections'])}"
                for index, row in enumerate(data["areas"], 1)
            ]
            facts.append(" e ".join(values) + ".")
        elif tool == "resumir_deteccoes":
            dimension = query["arguments"].get("group_by")
            if dimension in {"country", "sensor"} and (
                rows := data.get(f"by_{dimension}")
            ):
                row = max(rows, key=lambda item: item["detections"])
                ties = sum(item["detections"] == row["detections"] for item in rows)
                if ties == 1:
                    name = (
                        row[dimension].upper()
                        if dimension == "sensor"
                        else row[dimension]
                    )
                    facts.append(
                        f"{name} liderou o recorte com {format_count(row['detections'])}."
                    )
                else:
                    facts.append(
                        f"{ties} categorias empataram na maior contagem, com {format_count(row['detections'])} cada."
                    )
            else:
                facts.append(
                    f"O recorte de {label} soma {format_count(data['total_detections'])}."
                    if label
                    else f"O recorte soma {format_count(data['total_detections'])}."
                )
        elif (
            tool == "consultar_frp"
            and (value := data.get("frp_distribution", {}).get("median_mw")) is not None
        ):
            power = f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")
            facts.append(
                f"{label}: FRP mediana de {power} MW."
                if label
                else f"A FRP mediana foi de {power} MW."
            )
        elif peak := series_peak(query):
            facts.append(
                f"{label}: {peak[1][0].lower() + peak[1][1:]}" if label else peak[1]
            )
    return " ".join(facts[:4])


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
            and (top or not show_all)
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
    fallback: str,
    *,
    region: str | None,
    adaptive: bool = False,
) -> tuple[str, list[dict]]:
    question = plain(question)
    chart = bool(CHART.search(question))
    table = bool(TABLE.search(question))
    only_text = bool(TEXT_ONLY.search(question))
    only_view = bool(VIEW_ONLY.search(question)) and not only_text
    mixed = (chart or table) and bool(MIXED.search(question)) and not only_view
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
    if (
        adaptive
        and not only_text
        and not table
        and re.search(
            r"\b(?:evolucao|serie|mensal|semanal|diari[ao]|por mes|mes a mes)\b",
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
    if len(queries) == 1:
        query = queries[0]
        if (
            query["tool"] == "resumir_deteccoes"
            and (region or COUNT.search(question))
            and not mentions_total(message, query["data"]["total_detections"])
        ):
            message = fallback
        if peak := series_peak(query):
            total, fallback = peak
            if PEAK.search(question) and not mentions_total(message, total):
                message = fallback
    if only_view and selected:
        message = ""
    elif (adaptive and fallback and (message or not selected or mixed)) or (
        not message and (not selected or mixed or only_text)
    ):
        message = fallback
    return message, chart_views(selected, queries, question, adaptive)
