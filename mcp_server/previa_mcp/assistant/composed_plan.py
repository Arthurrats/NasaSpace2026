import asyncio
import json
import re
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..data.calendar import MONTHS
from ..data.filters import Grouping, Period
from ..data.observation_scope import ObservationScope
from .activity import Activity, describe_scope, visible_parameters
from .intent import ISO_DATE, MIN_FRP, MONTH_MENTION, YEAR
from .model import complete
from .operation_narration import plan_narration
from .planning import winner_basis
from .query_execution import Query
from .query_plan import plain
from .query_types import ConversationContext

Action = Literal["summary", "compare", "hotspots", "series", "group", "power", "records", "statistics"]
LABELS = {
    "summary": "Indicadores do recorte",
    "compare": "Comparação de recortes",
    "hotspots": "Pontos de maior FRP",
    "series": "Evolução por período",
    "group": "Detecções por categoria",
    "power": "Distribuição da FRP",
    "records": "Registros de detecção",
    "statistics": "Estatísticas por intervalo",
}
TOOLS = {
    "summary": "resumir_deteccoes",
    "hotspots": "pontos_maior_frp",
    "series": "consultar_serie",
    "group": "resumir_deteccoes",
    "power": "consultar_frp",
    "records": "consultar_deteccoes",
    "statistics": "estatisticas_deteccoes",
}


class AnalysisStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Action
    scopes: list[ObservationScope] = Field(default_factory=list, max_length=5)
    use_winner: bool = False
    period: Period | None = None
    group_by: Grouping | None = None
    limit: int | None = Field(default=None, ge=1, le=25)
    compare_by: Literal["detections", "frp"] = "detections"

    @model_validator(mode="after")
    def check_scopes(self):
        if self.action == "compare":
            unique = {scope.model_dump_json() for scope in self.scopes}
            if self.use_winner or len(unique) != len(self.scopes) or len(unique) < 2:
                raise ValueError("Uma comparação precisa de recortes distintos.")
        elif len(self.scopes) != int(not self.use_winner):
            raise ValueError("Use um recorte por etapa ou o líder da comparação.")
        if self.action == "group" and not self.group_by:
            raise ValueError("O agrupamento precisa de uma dimensão.")
        return self


class AnalysisPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    steps: list[AnalysisStep] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def check_order(self):
        comparison_seen = False
        for step in self.steps:
            if step.use_winner and not comparison_seen:
                raise ValueError("Consulte os recortes antes de usar o resultado da comparação.")
            comparison_seen |= step.action == "compare"
        return self


def _scope_key(scope: dict) -> tuple:
    if scope.get("state"):
        return "state", scope["state"]
    if scope.get("region"):
        return "region", scope["region"]
    return "country", scope.get("country", "all")


def _covers_request(
    plan: AnalysisPlan, operations: list[str], named: list[dict], question: str, year: int,
) -> bool:
    actions = {step.action for step in plan.steps}
    aliases = {"ranking": "group"}
    expected = {aliases.get(action, action) for action in operations}
    if "compare" in expected:
        expected.discard("summary")
    if winner_basis(question) and {"compare", "hotspots"} <= expected and not any(
        step.action == "hotspots" and step.use_winner for step in plan.steps
    ):
        return False
    if not expected <= actions:
        return False
    scopes = [scope for step in plan.steps for scope in step.scopes]
    used = {_scope_key(scope.model_dump()) for scope in scopes}
    locations = {_scope_key(scope) for scope in named}
    if locations and (not locations <= used or used - locations - {("country", "all")}):
        return False
    if len(locations) > 1 and "compare" in actions:
        compared = {
            _scope_key(scope.model_dump())
            for step in plan.steps if step.action == "compare" for scope in step.scopes
        }
        if not locations <= compared:
            return False
    requested_months = {MONTHS.index(month) + 1 for month in MONTH_MENTION.findall(question)}
    if requested_months:
        if any(not scope.start_date or not scope.end_date for scope in scopes):
            return False
        bounds = {bound.month for scope in scopes for bound in (scope.start_date, scope.end_date)}
        if not requested_months <= bounds:
            return False
    count = re.search(r"\b(?:top )?(\d{1,2}) (?:pontos|focos|deteccoes)\b", question)
    if count and "hotspots" in expected and any(
        step.limit != min(25, int(count[1])) for step in plan.steps if step.action == "hotspots"
    ):
        return False
    if YEAR.search(question) and any(
        bound is not None and bound.year != year
        for scope in scopes for bound in (scope.start_date, scope.end_date)
    ):
        return False
    return True


def _normalize_plan(
    raw: str, question: str, countries: dict[str, str], context: ConversationContext | None
) -> dict:
    payload = json.loads(raw)
    steps = payload.get("steps") if isinstance(payload, dict) else None
    if not isinstance(steps, list) or any(not isinstance(step, dict) for step in steps):
        raise ValueError("Plano inválido.")

    basis = winner_basis(question)
    rankings = [index for index, step in enumerate(steps) if step.get("action") == "hotspots"]
    if basis and len(rankings) == 1 and any(
        step.get("action") == "compare" for step in steps[:rankings[0]]
    ):
        steps[rankings[0]].update(scopes=[], use_winner=True)

    previous = (
        context.parameters.model_dump(mode="json", exclude_none=True)
        if context and re.search(r"^(?:e |agora )|\b(?:mesmo recorte|nesse periodo|desses dados)\b", question)
        else {}
    )
    sensors = set(re.findall(r"\b(?:modis|viirs)\b", question))
    minimum = MIN_FRP.search(question)
    turn = (
        "night" if re.search(r"\b(?:noturn[oa]s?|a noite)\b", question) else
        "day" if re.search(r"\b(?:diurn[oa]s?|de dia)\b", question) else previous.get("daynight")
    )
    supplied_dates = any(pattern.search(question) for pattern in (MONTH_MENTION, YEAR, ISO_DATE))
    for step in steps:
        if step.get("action") == "compare" and (basis or any(item.get("use_winner") for item in steps)):
            step["compare_by"] = basis or "detections"
        scopes = step.get("scopes", [])
        if not isinstance(scopes, list):
            raise ValueError("Recortes inválidos.")
        for scope in scopes:
            if not isinstance(scope, dict):
                raise ValueError("Recorte inválido.")
            for key in ("country", "state", "region", "sensor", "start_date", "end_date"):
                if scope.get(key) in (None, ""):
                    scope.pop(key, None)
            if len(sensors) == 1:
                scope["sensor"] = next(iter(sensors))
            elif not sensors:
                scope["sensor"] = previous.get("sensor", "all")
            scope["min_frp_mw"] = (
                float(minimum[1].replace(",", ".")) if minimum else previous.get("min_frp_mw")
            )
            scope["daynight"] = turn
            scope["bbox"] = previous.get("bbox")
            if not supplied_dates:
                scope["start_date"] = previous.get("start_date")
                scope["end_date"] = previous.get("end_date")
            if isinstance(country := scope.get("country"), str):
                scope["country"] = countries.get(plain(country), plain(country))
            if isinstance(state := scope.get("state"), str):
                scope["state"] = state.upper()
            if isinstance(region := scope.get("region"), str):
                scope["region"] = plain(region).replace(" ", "-")
    return payload


async def propose_analysis(
    ollama: httpx.AsyncClient, model: str, history: list[dict], activity: Activity,
    question: str, operations: list[str], named: list[dict], catalog: dict,
    countries: dict[str, str], context: ConversationContext | None,
) -> AnalysisPlan | None:
    year = catalog.get("archive_year")
    if not year:
        return None
    activity.add(
        "plan_start", "Interpretando as partes da pergunta e seus recortes", model=model,
        narration="Vou separar as partes da pergunta e definir quais consultas precisam ser feitas.",
    )
    info = {
        "archive_year": year,
        "country_ids": sorted(set(countries.values())),
        "states": {item["code"]: item["name"] for item in catalog.get("states", [])},
        "mentioned_areas": named,
        "suggested_actions": operations,
        "previous_scope": context.parameters.model_dump(mode="json", exclude_none=True) if context else None,
    }
    instructions = (
        "Build a JSON execution plan for the latest request about the PrevIA satellite fire detections. "
        "Only plan requested tasks. Split distinct needs into ordered steps and keep each area and "
        "its own time range, sensor and filters. Scope dates are inclusive ISO dates in archive_year. "
        "When a month is named, set both dates for that month on the corresponding scope. "
        "summary means totals and peak; compare means two or more independent scopes; "
        "hotspots ranks individual points by FRP in MW; records means recent points; "
        "series is counts over time; group ranks categories; power describes FRP distribution; "
        "statistics computes indicators over daily, weekly or monthly counts. "
        "For a follow-up about the winning place after a comparison, set use_winner true and scopes empty. "
        "Choose the winner by count if the user asks which place had more detections, even when "
        "the next step ranks individual hot spots by FRP. "
        "For a different operation on each place, use separate steps. A simple panoramic request can "
        "combine summary with a series or grouped counts if the question asks for patterns. "
        "Use the country IDs or state codes supplied here. Use region only for official Brazilian "
        "regions, with country brasil. Do not guess coordinates or answer the question yet.\n"
        + json.dumps(info, ensure_ascii=False)
    )
    try:
        async with asyncio.timeout(18):
            response = await complete(
                ollama, model, False, [{"role": "system", "content": instructions}, *history[-5:]], [],
                response_format=AnalysisPlan.model_json_schema(), max_tokens=600,
            )
        plan = AnalysisPlan.model_validate(_normalize_plan(response["content"], question, countries, context))
        if _covers_request(plan, operations, named, question, year):
            activity.add(
                "plan_ready", "Plano interpretado · " + " → ".join(LABELS[step.action] for step in plan.steps),
                stage="intenção", status="done", detail=" · ".join(LABELS[step.action] for step in plan.steps),
                steps=[step.action for step in plan.steps], model=model,
                narration=plan_narration([LABELS[step.action] for step in plan.steps]),
            )
            return plan
    except (KeyError, TypeError, ValueError, TimeoutError, httpx.HTTPError, ValidationError):
        pass
    activity.add("plan_fallback", "Usando o plano validado do PrevIA para os filtros explícitos")
    return None


async def execute_analysis(plan: AnalysisPlan, query: Query, activity: Activity) -> bool:
    winner = None
    incomplete = False
    for step in plan.steps:
        scopes = [scope.model_dump(mode="json", exclude_none=True, exclude_unset=True) for scope in step.scopes]
        if step.use_winner:
            if winner is None:
                incomplete = True
                activity.add(
                    "plan_skip", "A comparação não identificou um líder único",
                    stage="processamento", status="skipped", detail="A etapa dependente ficou sem recorte.",
                )
                continue
            scopes = [winner]
            activity.add(
                "plan_dependency", "Usando o recorte líder", parameters=visible_parameters(winner),
                narration=f"Vou usar o recorte que ficou na frente. {describe_scope(winner)}.",
            )
        if step.action == "compare":
            name = "comparar_recortes" if len(scopes) == 2 else "comparar_multiplos_recortes"
            params = {"primeiro": scopes[0], "segundo": scopes[1]} if len(scopes) == 2 else {"recortes": scopes}
        else:
            name = TOOLS[step.action]
            scope = scopes[0]
            params = {"recorte": scope} if step.action in {"hotspots", "power", "statistics"} else dict(scope)
            if step.action in {"hotspots", "records"} and step.limit is not None:
                params["limit"] = step.limit
            if step.action in {"series", "statistics"}:
                params["period"] = step.period or ("day" if step.action == "statistics" else "month")
            if step.action == "group":
                params["group_by"] = step.group_by
        result = await query(name, params)
        incomplete |= "error" in result
        if step.action == "compare":
            areas = result.get("data", {}).get("areas", [])
            field = "total_frp_mw" if step.compare_by == "frp" else "total_detections"
            order = sorted(range(len(areas)), key=lambda index: areas[index][field], reverse=True)
            winner = (
                scopes[order[0]] if len(order) >= 2 and areas[order[0]][field] > areas[order[1]][field] else None
            )
    return incomplete
