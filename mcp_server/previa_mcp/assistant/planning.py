import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..data.calendar import month_dates
from ..data.filters import Scope
from .intent import HOTSPOT_RANKING, REGION_MENTION, STATUS, GROUPS, ISO_DATE, YEAR, MONTH_MENTION, observation_filters, question_text, state_matches
from .query_plan import plain
from .query_types import ConversationContext
from .retrieval import RAG_REQUEST

Operation = Literal[
    "summary", "ranking", "compare", "series", "power", "records", "forecast", "sectors", "statistics", "hotspots"
]
Target = Literal["scope", "each", "first", "second", "leader"]

TOOLS = {
    "hotspots": "pontos_maior_frp",
    "statistics": "estatisticas_deteccoes",
    "summary": "resumir_deteccoes",
    "ranking": "resumir_deteccoes",
    "compare": "comparar_recortes",
    "series": "consultar_serie",
    "power": "consultar_frp",
    "records": "consultar_deteccoes",
    "forecast": "consultar_previsao",
    "sectors": "consultar_setores",
}
SIGNALS = {
    "statistics": r"\b(?:media|mediana|desvio padrao|estatisticas|(?:minim[oa]|maxim[oa]) (?:de deteccoes|de focos|por (?:dia|semana|mes))|dias ativos|intervalos ativos)\b",
    "compare": r"\bcompar\w*\b",
    "ranking": r"\b(?:ranking|lider|pais(?:es)? (?:com|(?:que )?(?:teve|tiveram)) mais|(?:maiores|principais) paises|por pais)\b",
    "series": r"\b(?:evolucao|serie|linha do tempo|mensal|semanal|diari[ao]|mes a mes|por (?:dia|semana|mes)|variou|variaram)\b",
    "summary": r"\b(?:quantas|quantos|contagem|total|metricas|indicadores|pico)\b",
    "power": r"\b(?:distribuicao de (?:frp|potencia)|(?:mediana|distribuicao|valor|faixas?) (?:da|de) frp|(?:e|tambem|agora|qual) (?:a |o )?(?:frp|potencia radiativa))\b",
    "records": r"\b(?:registros|coordenadas|pontos de (?:calor|incendio)|liste as deteccoes)\b",
    "forecast": r"\b(?:projecao|previsao|estime|preveja)\b",
    "sectors": r"\b(?:setores|por setor)\b",
}
LEADER = re.compile(
    r"\b(?:lider|vencedor|primeiro lugar|(?:pais|estado|recorte) (?:com|(?:que )?teve) mais|do que (?:mais|teve mais)|quem (?:mais|teve mais))\b"
)
CONTINUATION = re.compile(
    r"^(?:e |agora\b|tambem\b)|\b(?:mesmo recorte|nesse recorte|nesse estado|nesse periodo|desses dados|com esses dados|da consulta anterior)\b"
)
COUNT_WINNER = re.compile(
    r"\b(?:quem|recorte|pais|estado|regiao) (?:que )?"
    r"(?:(?:teve|tiver|tem|com|registrou|concentrou) )?"
    r"(?:mais|o maior numero de) (?:deteccoes|focos|registros)\b"
)
POWER_WINNER = re.compile(
    r"\b(?:quem|recorte|pais|estado|regiao) (?:que )?(?:teve|tiver|com|registrou) "
    r"(?:a )?(?:mais|maior) (?:frp|potencia radiativa)\b"
)


def winner_basis(question: str) -> Literal["detections", "frp"] | None:
    if COUNT_WINNER.search(question):
        return "detections"
    if POWER_WINNER.search(question):
        return "frp"
    return None


EXPLORATION = re.compile(
    r"\b(?:analise|investigue|panorama|principais padroes|comportamento|o que (?:mudou|aconteceu))\b"
)
EXPLORATORY_OPERATIONS = ("summary", "series", "power", "records")
GROUP = re.compile(r"\bpor (pais|sensor|satelite|turno|hora|intensidade)\b")
MONTHLY = re.compile(r"\b(?:mensal|por mes|mes a mes)\b")
GRAPH = re.compile(r"\b(?:grafico|visualizacao)\b")
RECORD_QUANTITY = re.compile(
    r"\b(\d{1,5}) (?:primeir[oa]s |ultim[oa]s )?(?:registros|pontos|focos|deteccoes)\b"
)
LIST_DETECTIONS = re.compile(r"\b(?:liste|traga) (?:todas )?(?:as )?deteccoes\b")
ALL_RECORDS = re.compile(r"\b(?:todos|todas|complet[oa])\b")


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Operation
    target: Target


class WorkPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    steps: list[Step] = Field(min_length=1, max_length=4)


@dataclass
class Work:
    plan: WorkPlan
    filters: dict
    scopes: list[dict]
    period: str
    grouping: str | None
    needs_leader: bool
    record_limit: int | None
    exploratory: bool = False
    statistic: str = "estatisticas_deteccoes"
    window: int | None = None
    statistic_period: str = "day"
    forecast: dict | None = None
    compare_by: Literal["detections", "frp"] = "detections"
    additional_statistics: bool = False

    def validate(self, candidate: WorkPlan) -> bool:
        operations = {step.operation for step in candidate.steps}
        return 2 <= len(operations) == len(candidate.steps) <= 3 and all(
            step.operation in EXPLORATORY_OPERATIONS and step.target == "scope"
            for step in candidate.steps
        )


def goals(question: str, context: ConversationContext | None) -> list[Operation]:
    matches = [
        (m.start(), name)
        for name, pattern in SIGNALS.items()
        if (m := re.search(pattern, question))
    ]
    operations = [name for _, name in sorted(matches)]
    hotspots = HOTSPOT_RANKING.search(question)
    if hotspots:
        operations = [part for part in operations if part not in {"records", "power"}]
        operations.append("hotspots")
    if (
        {"statistics", "series"} <= set(operations)
        and not GRAPH.search(question)
        and not re.search(r"\b(?:serie|evolucao|linha do tempo)\b", question)
    ):
        operations.remove("series")
    if not hotspots and "records" not in operations and (
        RECORD_QUANTITY.search(question) or (not operations and LIST_DETECTIONS.search(question))
    ):
        operations.append("records")
    if not operations and re.search(r"\b(?:metricas|indicadores|pico)\b", question):
        operations.append("summary")
    if GROUP.search(question) and not {"summary", "ranking", "compare"}.intersection(operations):
        operations.append("summary")
    if (
        GRAPH.search(question)
        and not re.search(r"\bsem grafico\b", question)
        and (
            not operations
            or operations == ["summary"] and not GROUP.search(question)
            or operations == ["statistics"] and "media movel" not in question
        )
    ):
        operations.append("series")
    if (
        "compare" in operations
        and "ranking" in operations
        and not re.search(r"\b(?:ranking|por pais|principais paises)\b", question)
    ):
        operations.remove("ranking")
    if LEADER.search(question) and any(
        name in operations for name in ("series", "power", "records", "hotspots")
    ):
        if "compare" not in operations and "ranking" not in operations:
            operations.insert(0, "ranking")
        operations.sort(key=lambda name: name not in {"ranking", "compare"})
    if "statistics" in operations:
        if re.search(r"\b(?:media|mediana|desvio padrao|minim[oa]|maxim[oa]) (?:d[aeo] )?(?:frp|potencia)\b", question):
            operations.remove("statistics")
            if "power" not in operations:
                operations.append("power")
        elif "series" in operations and "media movel" in question:
            operations.remove("series")
    return operations[:4]


def wants_exploration(
    question: str, data_request: bool, context: ConversationContext | None
) -> bool:
    return bool(
        EXPLORATION.search(question)
        and (data_request or (context and CONTINUATION.search(question)))
    )


@dataclass
class RequestIntent:
    operations: list[Operation]
    exploratory: bool
    label: str


def identify_request(question: str, data_request: bool, context: ConversationContext | None) -> RequestIntent:
    operations = goals(question, context) if data_request or context else []
    exploratory = not operations and wants_exploration(question, data_request, context)
    if data_request and not operations and not exploratory and not RAG_REQUEST.search(question):
        operations = ["summary"]
    if "compare" in operations:
        label = "Comparação"
    elif "forecast" in operations:
        label = "Previsão"
    elif exploratory or {"statistics", "power", "ranking", "hotspots"}.intersection(operations):
        label = "Análise de dados"
    else:
        label = "Consulta ao acervo"
    return RequestIntent(operations, exploratory, label)


def named_scope_mentions(raw: str, catalog: dict, countries: dict[str, str]) -> list[tuple[int, dict]]:
    question = question_text(raw)
    states = state_matches(raw, catalog)
    locations = [
        (
            question.find(plain(item["name"])),
            {"country": "brasil", "state": item["code"]},
        )
        for item in states
    ]
    regions = list(REGION_MENTION.finditer(question))
    foreign = any(code != "brasil" and re.search(rf"\b{re.escape(name)}\b", question)
                  for name, code in countries.items())
    status = STATUS.fullmatch(question)
    region_status = (status["place"].replace(" ", "-") if status else None)
    if region_status in {"norte", "nordeste", "centro-oeste", "sudeste", "sul"}:
        locations.append((status.start("place"), {"country": "brasil", "region": region_status}))
    if regions and not foreign:
        locations.extend(
            (match.start(), {"country": "brasil", "region": match[1].replace(" ", "-")})
            for match in regions
        )
    seen = set()
    for name, code in sorted(
        countries.items(), key=lambda pair: question.find(pair[0])
    ):
        if code in seen or ((states or regions and not foreign) and code == "brasil"):
            continue
        if match := re.search(rf"\b{re.escape(name)}\b", question):
            locations.append((match.start(), {"country": code}))
            seen.add(code)
    ordered = {}
    for offset, scope in sorted(locations, key=lambda item: item[0]):
        ordered.setdefault(tuple(scope.items()), (offset, scope))
    return list(ordered.values())


def named_scopes(raw: str, catalog: dict, countries: dict[str, str]) -> list[dict]:
    return [scope for _, scope in named_scope_mentions(raw, catalog, countries)]


def assign_comparison_months(question: str, mentions: list[tuple[int, dict]], year: int) -> list[dict]:
    scopes = []
    for index, (start, scope) in enumerate(mentions):
        end = mentions[index + 1][0] if index + 1 < len(mentions) else len(question)
        months = set(MONTH_MENTION.findall(question[start:end]))
        if len(months) != 1:
            return []
        scopes.append({**scope, **month_dates(year, months.pop())})
    return scopes


def forecast_options(question: str) -> dict:
    params = {}
    if year := YEAR.search(question):
        params["year"] = int(year[0])
    methods = {
        "holt_winters": r"holt[ _-]winters",
        "weekday_average": r"weekday_average|media (?:por|do) dia da semana",
        "weekly_naive": r"weekly_naive|naiv[eo] semanal",
        "seasonal_linear": r"seasonal_linear|tendencia linear sazonal",
        "annual_naive": r"annual_naive|sazonal anual",
    }
    for name, pattern in methods.items():
        if re.search(rf"\b(?:{pattern})\b", question):
            params["model"] = name
            break
    months = re.search(r"\b(?:proximos? |horizonte de |para |por )(\d{1,2}) (?:mes|meses)\b", question)
    days = re.search(r"\b(?:proximos? |horizonte de |para |por )(\d{1,2}) dias?\b", question)
    if months:
        params.setdefault("model", "annual_naive")
    if horizon := months or days:
        params["horizon"] = int(horizon[1])
    return params


def requested_statistics(question: str) -> list[str]:
    names = {
        "media": "media_deteccoes",
        "mediana": "mediana_deteccoes",
        "desvio padrao": "desvio_padrao_deteccoes",
        "minimo": "minimo_deteccoes",
        "minima": "minimo_deteccoes",
        "maximo": "maximo_deteccoes",
        "maxima": "maximo_deteccoes",
        "dias ativos": "intervalos_ativos",
        "intervalos ativos": "intervalos_ativos",
    }
    question = re.sub(r"\bmedia movel\b", "", question)
    return list(dict.fromkeys(tool for phrase, tool in names.items() if re.search(rf"\b{phrase}\b", question)))


def build_work(
    raw: str,
    question: str,
    operations: list[Operation],
    catalog: dict,
    countries: dict[str, str],
    context: ConversationContext | None,
    seed: tuple[str, dict] | None,
    *,
    exploratory: bool = False,
) -> Work | None:
    year = catalog.get("archive_year")
    if not year:
        return None
    mentions = named_scope_mentions(raw, catalog, countries)
    scopes = [scope for _, scope in mentions]
    months = list(dict.fromkeys(MONTH_MENTION.findall(question)))
    compare_months = (
        "compare" in operations and len(scopes) <= 1 and len(months) == 2
        and not ISO_DATE.search(question)
    )
    paired_scopes = (
        assign_comparison_months(question, mentions, year)
        if "compare" in operations and len(mentions) > 1 and len(months) > 1 and not ISO_DATE.search(question)
        else []
    )
    if paired_scopes:
        scopes = paired_scopes
    filter_question = MONTH_MENTION.sub("", question) if compare_months or paired_scopes else question
    filters = observation_filters(filter_question, year)
    if filters is None:
        return None
    if len(scopes) > 5:
        return None
    previous = context and Scope.model_validate(
        context.parameters.model_dump()
    ).model_dump(mode="json", exclude_none=True)
    if previous and CONTINUATION.search(question):
        if not (
            YEAR.search(question)
            or ISO_DATE.search(question)
            or filters["start_date"] != f"{year}-01-01"
            or filters["end_date"] != f"{year}-12-31"
        ):
            filters.pop("start_date")
            filters.pop("end_date")
        if scopes and any(
            any(previous.get(key) != scope.get(key) for key in ("country", "state", "region"))
            for scope in scopes
        ):
            previous = {
                key: value
                for key, value in previous.items()
                if key not in {"country", "state", "region", "bbox"}
            }
        filters = {**previous, **filters}
    elif seed and seed[0] not in {"comparar_recortes", "consultar_previsao"}:
        fields = seed[1].get("recorte", seed[1])
        filters = {
            **Scope.model_validate(fields).model_dump(mode="json", exclude_none=True),
            **filters,
        }
    if scopes:
        filters.update(scopes[0])
    else:
        scopes = [{}]

    sensors = list(dict.fromkeys(re.findall(r"\b(?:modis|viirs)\b", question)))
    if "compare" in operations and len(scopes) == 1 and len(sensors) == 2:
        scopes = [{**scopes[0], "sensor": sensor} for sensor in sensors]
    if compare_months and len(scopes) == 1:
        scopes = [{**scopes[0], **month_dates(year, month)} for month in months]
    if "compare" in operations and len(scopes) < 2:
        return None

    needs_leader = bool(LEADER.search(question) or winner_basis(question)) and any(
        operation in {"compare", "ranking"} for operation in operations
    )
    if exploratory:
        operations = ["summary", "series"]
    steps = []
    for operation in operations:
        if operation in {"ranking", "compare"}:
            target = "scope"
        elif needs_leader:
            target = "leader"
        elif len(scopes) > 1:
            target = "each"
        else:
            target = "scope"
        steps.append(Step(operation=operation, target=target))
    period = (
        "day"
        if re.search(r"\b(?:por dia|diari[ao])\b", question)
        else "week"
        if re.search(r"\b(?:semanal|por semana)\b", question)
        else "month"
    )
    group = GROUP.search(question)
    grouping = "country" if "ranking" in operations else None
    if group:
        grouping = GROUPS.get(group[1], "country")
    elif re.search(r"\branking (?:de|por) sensores\b", question):
        grouping = "sensor"
    requested = requested_statistics(question)
    statistic = next(iter(requested)) if len(requested) == 1 else "estatisticas_deteccoes"
    window = None
    if "media movel" in question:
        statistic = "media_movel_deteccoes"
        if match := re.search(r"media movel (?:de |com janela de )?(\d{1,2})", question):
            window = max(2, min(90, int(match[1])))
    return Work(
        WorkPlan(steps=steps),
        filters,
        scopes,
        period,
        grouping,
        needs_leader,
        requested_record_limit(question)
        or (int(top[1]) if (top := re.search(r"\btop (\d{1,2})\b", question)) and int(top[1]) else None),
        exploratory,
        statistic,
        window,
        period if period != "month" or MONTHLY.search(question) else "day",
        forecast_options(question) if "forecast" in operations else None,
        winner_basis(question) or "detections",
        statistic == "media_movel_deteccoes" and bool(requested),
    )


def scope_for(filters: dict, scope: dict) -> dict:
    geography = ("country", "state", "region")
    if any(key in scope for key in geography) and any(scope.get(key) != filters.get(key) for key in geography):
        filters = {key: value for key, value in filters.items() if key not in {"state", "region", "bbox"}}
    return {**filters, **scope}


def arguments(work: Work, operation: Operation, scope: dict) -> dict:
    fields = scope_for(work.filters, scope)
    if operation == "compare":
        scopes = [scope_for(work.filters, item) for item in work.scopes]
        if len(scopes) == 2:
            return {"primeiro": scopes[0], "segundo": scopes[1]}
        return {"recortes": scopes}
    if operation in {"ranking", "summary"} and work.grouping:
        if (
            operation == "ranking"
            and work.grouping == "country"
            and len(work.scopes) == 1
            and not work.scopes[0]
            and "state" not in fields
        ):
            fields["country"] = "all"
        return {**fields, "group_by": work.grouping}
    if operation == "statistics":
        params = {"recorte": fields, "period": work.statistic_period}
        if work.window is not None:
            params["window"] = work.window
        return params
    if operation == "hotspots":
        return {"recorte": fields, "limit": min(25, work.record_limit or 5)}
    if operation == "power":
        return {"recorte": fields}
    if operation == "series":
        return {**fields, "period": work.period}
    if operation == "records" and work.record_limit is not None:
        return {**fields, "limit": work.record_limit}
    if operation == "forecast":
        return {
            **{key: fields[key] for key in ("country", "sensor", "bbox") if key in fields},
            **(work.forecast or {}),
        }
    if operation == "sectors":
        fields.pop("state", None)
    return fields


def requested_record_limit(question: str) -> int | None:
    if match := RECORD_QUANTITY.search(question):
        return min(200, max(1, int(match[1])))
    return 25 if ALL_RECORDS.search(question) else None
