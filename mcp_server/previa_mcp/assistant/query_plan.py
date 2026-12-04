import re
from collections.abc import Awaitable, Callable
from typing import Any
from unicodedata import normalize

from mcp import ClientSession

from ..data.calendar import MONTHS, month_dates
from .query_types import ConversationContext, QueryOptionsUnion

COUNT = re.compile(
    r"quant(?:as deteccoes|os focos)(?: (?P<sensor>modis|viirs))? "
    r"(?:houve|ocorreram|foram detectad[ao]s) (?:no|na|em) "
    r"(?P<country>[a-z ]+?)(?: em (?:(?P<month>"
    + "|".join(MONTHS)
    + r") de )?(?P<year>[1-9][0-9]{3}))?"
)
COUNTRIES = re.compile(
    r"(?:quais paises (?:existem|estao disponiveis) no acervo|"
    r"liste (?:os )?paises(?: disponiveis)?(?: (?:do|no) acervo)?)"
)
FORECAST_MODELS = re.compile(r"\b(?:modelos|metodos) de (?:previsao|projecao)\b")
COUNTRY_RANKING = re.compile(
    r"(?:qual (?:e )?o |mostre o |exiba o )?ranking de deteccoes"
    r"(?: (?P<sensor>modis|viirs))? por pais(?: no acervo)?"
    r"(?: em (?:(?P<month>" + "|".join(MONTHS) + r") de )?(?P<year>[1-9][0-9]{3}))?"
)
COMPARE = re.compile(
    r"compare (?:as )?deteccoes(?: (?P<sensor>modis|viirs))? (?:d[oa]|em) "
    r"(?P<first>[a-z ]+?) (?:e|com) (?:(?:d[oa]|em|o|a) )?(?P<second>[a-z ]+?)"
    r"(?: em (?:(?P<month>" + "|".join(MONTHS) + r") de )?(?P<year>[1-9][0-9]{3}))?"
)
QueryPlan = tuple[str, dict[str, Any]]
CountryLookup = Callable[[], Awaitable[dict[str, str]]]
COUNTRY_FOLLOWUP = re.compile(r"e (?:no|na|em) ([a-z ]+)")
SENSOR_FOLLOWUP = re.compile(
    r"e (?:com (?:o sensor )?|para (?:o sensor )?)(modis|viirs)"
)
TURN_FOLLOWUP = {
    "e de dia": "day",
    "e durante o dia": "day",
    "e a noite": "night",
    "e de noite": "night",
}
MONTH_FOLLOWUP = re.compile(r"e em (" + "|".join(MONTHS) + r")(?: de ([1-9][0-9]{3}))?")
NEXT_PAGE = re.compile(r"(?:mostre (?:a )?|ir para (?:a )?)?proxima pagina")


def structured_plan(parameters: QueryOptionsUnion) -> QueryPlan:
    fields = parameters.model_dump(
        mode="json", exclude={"operation"}, exclude_none=True
    )
    if parameters.operation == "hotspots":
        scope = {key: value for key, value in fields.items() if key not in {"limit", "offset"}}
        return "pontos_maior_frp", {"recorte": scope, "limit": parameters.limit, "offset": parameters.offset}
    if parameters.operation == "power":
        return "consultar_frp", {"recorte": fields}
    if parameters.operation == "summary":
        return "resumir_deteccoes", fields
    if parameters.operation == "series":
        return "consultar_serie", fields
    return "consultar_deteccoes", fields


def plain(text: str) -> str:
    ascii_text = normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return " ".join(ascii_text.split())


async def country_ids(session: ClientSession) -> dict[str, str]:
    result = await session.call_tool("listar_paises")
    if result.isError or not result.structuredContent:
        return {}
    return {
        plain(name): row["id"]
        for row in result.structuredContent["countries"]
        for name in (row["name"], row["id"])
    }


def scope(match: re.Match) -> dict:
    filters = {"sensor": match["sensor"] or "all"}
    if match["year"]:
        year = int(match["year"])
        if match["month"]:
            filters.update(month_dates(year, match["month"]))
        else:
            filters.update(start_date=f"{year}-01-01", end_date=f"{year}-12-31")
    return filters


async def followup_plan(
    lookup: CountryLookup, question: str, context: ConversationContext
) -> QueryPlan | None:
    parameters = context.parameters
    updates: dict[str, Any] = {}
    if match := MONTH_FOLLOWUP.fullmatch(question):
        previous = parameters.start_date or parameters.end_date
        if not match[2] and not previous:
            return None
        if (
            not match[2]
            and parameters.start_date
            and parameters.end_date
            and parameters.start_date.year != parameters.end_date.year
        ):
            return None
        updates = month_dates(int(match[2]) if match[2] else previous.year, match[1])
    elif match := SENSOR_FOLLOWUP.fullmatch(question):
        updates = {"sensor": match[1]}
    elif question in TURN_FOLLOWUP:
        updates = {"daynight": TURN_FOLLOWUP[question]}
    elif match := COUNTRY_FOLLOWUP.fullmatch(question):
        countries = await lookup()
        if country := countries.get(match[1]):
            updates = {"country": country}
            if country != parameters.country or parameters.state:
                updates["bbox"] = None
                updates["state"] = None
    elif (
        NEXT_PAGE.fullmatch(question)
        and context.has_more
        and parameters.operation in {"detections", "series", "hotspots"}
    ):
        offset = parameters.offset + parameters.limit
        if offset <= 1_000_000_000:
            return structured_plan(parameters.model_copy(update={"offset": offset}))
    if not updates:
        return None
    if parameters.operation in {"detections", "series", "hotspots"}:
        updates["offset"] = 0
    return structured_plan(
        type(parameters).model_validate({**parameters.model_dump(), **updates})
    )


async def plan_query(lookup: CountryLookup, question: str) -> QueryPlan | None:
    """Conserve recortes explícitos nas perguntas que correspondem a um formato simples."""
    question = plain(question).rstrip("?.!")
    if COUNTRIES.fullmatch(question):
        return "listar_paises", {}
    if match := COUNTRY_RANKING.fullmatch(question):
        return "resumir_deteccoes", {**scope(match), "group_by": "country"}
    if FORECAST_MODELS.search(question) and re.search(
        r"\b(?:quais|liste|mostre|exiba|disponiveis)\b", question
    ):
        return "listar_modelos_previsao", {}
    if match := COUNT.fullmatch(question):
        name = match["country"]
        country = "all" if name == "america do sul" else (await lookup()).get(name)
        if country:
            return "resumir_deteccoes", {"country": country, **scope(match)}
    if match := COMPARE.fullmatch(question):
        countries = await lookup()
        first, second = countries.get(match["first"]), countries.get(match["second"])
        if first and second:
            filters = scope(match)
            return (
                "comparar_recortes",
                {
                    "primeiro": {"country": first, **filters},
                    "segundo": {"country": second, **filters},
                },
            )
    return None
