import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..data.filters import Scope
from .activity import Activity, visible_parameters
from .intent import ISO_DATE, YEAR, observation_filters, state_matches
from .query_plan import plain
from .query_types import ConversationContext

Operation = Literal[
    "summary", "ranking", "compare", "series", "power", "records", "forecast", "sectors"
]
Target = Literal["scope", "each", "first", "second", "leader"]
Query = Callable[[str, dict], Awaitable[dict]]

TOOLS = {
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
    "compare": r"\bcompar\w*\b",
    "ranking": r"\b(?:ranking|lider|pais(?:es)? (?:com|(?:que )?(?:teve|tiveram)) mais|(?:maiores|principais) paises|por pais)\b",
    "series": r"\b(?:evolucao|serie|linha do tempo|mensal|semanal|diari[ao]|mes a mes|por mes|variou|variaram)\b",
    "summary": r"\b(?:quantas|quantos|contagem|total)\b",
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
EACH = re.compile(r"\b(?:ambos|dos dois|das duas|de cada|lado a lado)\b")
EXPLORATION = re.compile(
    r"\b(?:analise|investigue|panorama|principais padroes|comportamento|o que (?:mudou|aconteceu))\b"
)
EXPLORATORY_OPERATIONS = ("summary", "series", "power", "records")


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
    grouping: str
    needs_leader: bool
    require_each: bool
    exploratory: bool = False

    def validate(self, candidate: WorkPlan) -> bool:
        if self.exploratory:
            operations = {step.operation for step in candidate.steps}
            return 2 <= len(operations) == len(candidate.steps) <= 3 and all(
                step.operation in EXPLORATORY_OPERATIONS and step.target == "scope"
                for step in candidate.steps
            )
        expected = {step.operation: step.target for step in self.plan.steps}
        if len(candidate.steps) != len(expected):
            return False
        determined = False
        for step in candidate.steps:
            target = expected.pop(step.operation, None)
            if target is None or (
                target in {"leader", "scope"} and step.target != target
            ):
                return False
            if target == "each" and step.target not in (
                {"each"} if self.require_each else {"each", "first", "second"}
            ):
                return False
            if step.target == "leader" and not determined:
                return False
            determined |= step.operation in {"ranking", "compare"}
        return not expected


def goals(question: str, context: ConversationContext | None) -> list[Operation]:
    matches = [
        (m.start(), name)
        for name, pattern in SIGNALS.items()
        if (m := re.search(pattern, question))
    ]
    operations = [name for _, name in sorted(matches)]
    if (
        "compare" in operations
        and "ranking" in operations
        and not re.search(r"\b(?:ranking|por pais|principais paises)\b", question)
    ):
        operations.remove("ranking")
    if LEADER.search(question) and any(
        name in operations for name in ("series", "power", "records")
    ):
        if "compare" not in operations and "ranking" not in operations:
            operations.insert(0, "ranking")
        operations.sort(key=lambda name: name not in {"ranking", "compare"})
    if (
        len(operations) >= 2
        or (context and CONTINUATION.search(question))
        or (
            operations == ["ranking"]
            and re.search(
                r"\b(?:ranking|principais paises|maiores paises|top)\b", question
            )
        )
    ):
        return operations[:4]
    return []


def wants_exploration(
    question: str, data_request: bool, context: ConversationContext | None
) -> bool:
    return bool(
        EXPLORATION.search(question)
        and (data_request or (context and CONTINUATION.search(question)))
    )


def named_scopes(raw: str, catalog: dict, countries: dict[str, str]) -> list[dict]:
    question = plain(raw)
    states = state_matches(raw, catalog)
    locations = [
        (
            question.find(plain(item["name"])),
            {"country": "brasil", "state": item["code"]},
        )
        for item in states
    ]
    seen = set()
    for name, code in sorted(
        countries.items(), key=lambda pair: question.find(pair[0])
    ):
        if code in seen or (states and code == "brasil"):
            continue
        if match := re.search(rf"\b{re.escape(name)}\b", question):
            locations.append((match.start(), {"country": code}))
            seen.add(code)
    return [value for _, value in sorted(locations, key=lambda item: item[0])]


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
    filters = observation_filters(question, year)
    if filters is None:
        return None
    scopes = named_scopes(raw, catalog, countries)
    if len(scopes) > 2 or (exploratory and len(scopes) > 1):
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
            any(previous.get(key) != scope.get(key) for key in ("country", "state"))
            for scope in scopes
        ):
            previous = {
                key: value
                for key, value in previous.items()
                if key not in {"country", "state", "bbox"}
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
    if "compare" in operations and len(scopes) != 2:
        return None

    needs_leader = bool(LEADER.search(question)) and any(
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
        elif len(scopes) == 2:
            target = "each"
        else:
            target = "scope"
        steps.append(Step(operation=operation, target=target))
    period = (
        "day"
        if re.search(r"\b(?:por dia|diari[ao])\b", question)
        else "week"
        if "semanal" in question
        else "month"
    )
    grouping = (
        "sensor"
        if re.search(r"\b(?:ranking (?:de|por) sensores|por sensor)\b", question)
        else "country"
    )
    return Work(
        WorkPlan(steps=steps),
        filters,
        scopes,
        period,
        grouping,
        needs_leader,
        bool(EACH.search(question)),
        exploratory,
    )


def scope_for(filters: dict, scope: dict) -> dict:
    if (
        "country" in scope
        and "state" not in scope
        and scope["country"] != filters.get("country")
    ):
        filters = {
            key: value for key, value in filters.items() if key not in {"state", "bbox"}
        }
    return {**filters, **scope}


def arguments(work: Work, operation: Operation, scope: dict) -> dict:
    fields = scope_for(work.filters, scope)
    if operation == "compare":
        first, second = (scope_for(work.filters, item) for item in work.scopes)
        return {"primeiro": first, "segundo": second}
    if operation == "ranking":
        if (
            work.grouping == "country"
            and len(work.scopes) == 1
            and not work.scopes[0]
            and "state" not in fields
        ):
            fields["country"] = "all"
        return {**fields, "group_by": work.grouping}
    if operation == "power":
        return {"recorte": fields}
    if operation == "series":
        return {**fields, "period": work.period}
    if operation == "forecast":
        return {
            key: value
            for key, value in fields.items()
            if key in {"country", "sensor", "bbox"}
        }
    if operation == "sectors":
        fields.pop("state", None)
    return fields


def leader(
    work: Work, operation: Operation, data: dict, countries: dict[str, str]
) -> dict | None:
    if operation == "compare":
        rows = [
            (row["total_detections"], scope)
            for row, scope in zip(data.get("areas", []), work.scopes)
        ]
    else:
        key = work.grouping
        rows = []
        for row in data.get(f"by_{key}", []):
            value = plain(row[key])
            value = countries.get(value) if key == "country" else value
            if value:
                rows.append((row["detections"], {key: value}))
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
            ).get("state"):
                incomplete = True
                activity.add(
                    "plan_skip",
                    "A ferramenta desta etapa atende recortes por país, sem filtro estadual",
                )
                continue
            result = await query(
                TOOLS[step.operation], arguments(work, step.operation, scope)
            )
            incomplete |= "error" in result
            if (
                "data" in result
                and work.needs_leader
                and step.operation in {"ranking", "compare"}
            ):
                winner = leader(work, step.operation, result["data"], countries)
    return incomplete
