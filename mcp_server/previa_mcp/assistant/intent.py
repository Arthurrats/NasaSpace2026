import re
from datetime import date

from ..data.calendar import MONTHS, month_dates
from ..data.filters import Scope
from .query_plan import CountryLookup, QueryPlan, plain, structured_plan
from .query_types import ConversationContext
from .retrieval import RAG_REQUEST, RAG_TOPIC

STATUS = re.compile(
    r"^(?:e )?(?:(?:me (?:diz|diga|fala|fale|conta|conte)|pode (?:me )?(?:dizer|falar))[,]? )?"
    r"(?:como (?:esta|ta|anda|vai)|(?:qual (?:e )?a situacao|(?:um |o )?panorama) (?:do|da|de|dos|das)) "
    r"(?:o |a |no |na |em )?(?P<place>[a-z ]+)$"
)
TERRITORY_FOLLOWUP = re.compile(r"^e (?:(?:o|a|no|na|em) )?(?P<place>[a-z ]+)$")
PLACE = re.compile(r"\b(?:no|na|do|da|em|sobre|estado)\b")
STATE_FOLLOWUP = re.compile(r"^e (?:no|na|em|para) (.+)$")
CURRENT = re.compile(
    r"\b(?:hoje|neste momento|em tempo real|ultimas horas|ultimos dias|noticias recentes|como esta o tempo|previsao do tempo)\b|\bagora$"
)
CONCEPT = re.compile(
    r"^(?:o que (?:e|significa) |defina |como (?:funciona|interpretar) |ola(?:[!,.?]|$))"
)
CREATIVE = re.compile(
    r"^(?:escreva|crie|traduza|invente|conte (?:uma? )?(?:historia|piada))\b"
)
DATA_ACTION = re.compile(
    r"\b(?:metricas|indicadores|estatisticas|previsao|projecao|media|mediana|mostre|busque|encontre|procure|pesquise|liste|consulte|compare|comparar|quantas|quantos|total|contagem|serie|evolucao|distribuicao|ranking|meses|pico|periodo|dados|panorama|focos|queimadas|detec\w*)\b"
)
FIRE_POINTS = r"(?:(?:pontos|focos|registros) (?:de |dos? )?(?:calor|inc(?:e|ie)ndios?|queimadas?)|pontos de deteccao)"
POINT_TOPIC = re.compile(rf"\b{FIRE_POINTS}\b")
POINT_FOLLOWUP = re.compile(
    rf"(?:e )?(?:os |as )?(?:{FIRE_POINTS}|focos|queimadas)(?: (?:hoje|agora|neste momento|em tempo real|mais recentes))?"
)
POINT_REFERENCE = re.compile(
    r"\b(?:nele|nela|ali|la|nesse (?:lugar|estado|pais)|nessa (?:regiao|area))\b"
)
SCOPE_REPLY = re.compile(r"^(?:e )?(?:no|na|do|da|em|entre|de|para|com) \S")
NEW_QUESTION = re.compile(
    r"\b(?:como|qual|quais|quanto|quantos|quantas|por que|explique|escreva|compare|previsao|clima|temperatura)\b"
)
MCP_RETRY = re.compile(
    r"^(?:mas )?(?:(?:voce |vc )?(?:tem|possui) (?:um )?(?:servidor )?mcp (?:pra|para) isso\b"
    r"|(?:use|utilize|acione) (?:o )?(?:servidor )?mcp\b)"
)
AGGREGATE = re.compile(
    r"\b(?:quantas?|quantos?|total|contagem|serie|evolucao|mensal|semanal|diari[ao]|por dia|por mes|por sensor|compar\w*|previsao|projecao|ranking|distribuicao)\b"
)
ARCHIVE_ACCESS = re.compile(
    r"\b(?:tem|tens|possui|consegue|pode|esta|voce|vc)\b.*"
    r"\b(?:(?:acesso(?: direto)?|conectad[oa]) (?:ao?s?|aos? arquivos? do) |"
    r"(?:acessar|consultar|ler|usar) (?:[oa]s? )?)"
    r"\b(?:banco de dados|base de dados|acervo|parquets?)\b"
)
YEAR = re.compile(r"\b(?:19|20)[0-9]{2}\b(?!\s*(?:mw|deteccoes|focos|registros|pontos)\b)")
ISO_DATE = re.compile(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b")
MONTH_WORD = "|".join(MONTHS)
MONTH_MENTION = re.compile(rf"\b(?:{MONTH_WORD})\b")
MONTH_RANGE = re.compile(rf"\b(entre|de) ({MONTH_WORD}) (e|r|a|ate) ({MONTH_WORD})\b")
MONTH_TYPOS = {
    month[:index] + month[index + 1] + month[index] + month[index + 2 :]: month
    for month in MONTHS
    for index in range(len(month) - 1)
    if month[index] != month[index + 1]
}
DATA_VIEW = re.compile(r"\b(?:grafico|tabela|serie)\b")
IMPLICIT_DATA_VIEW = re.compile(r"\b(?:grafico|tabela|serie) (?:no|na|em)\b")
MIN_FRP = re.compile(
    r"\b(?:frp minima(?: de)?|(?:frp )?(?:acima de|a partir de|maior que|pelo menos))\s+(\d+(?:[.,]\d+)?)\s*mw\b"
)
GROUPS = {
    "sensor": "sensor",
    "satelite": "satellite",
    "turno": "daynight",
    "hora": "hour",
    "intensidade": "intensity",
}


def question_text(raw: str) -> str:
    return plain(raw).rstrip("?.!/ ")


def asks_archive_access(question: str) -> bool:
    return bool(
        ARCHIVE_ACCESS.search(question)
        and not re.search(r"\b(?:mostr\w*|liste|quantas?|quantos?)\b", question)
    )


def wants_points(question: str) -> bool:
    return bool(
        (POINT_TOPIC.search(question) or POINT_FOLLOWUP.fullmatch(question))
        and not AGGREGATE.search(question)
        and not HOTSPOT_RANKING.search(question)
        and not RAG_REQUEST.search(question)
        and not CONCEPT.match(question)
        and not CREATIVE.match(question)
    )


def point_request(history: list[dict]) -> str | None:
    """Recover a point request followed by one or more replies with filters."""
    messages = [item["content"] for item in history if item["role"] == "user"]
    if messages and MCP_RETRY.match(question_text(messages[-1])):
        messages.pop()
    replies = []
    for raw in reversed(messages):
        question = question_text(raw)
        if wants_points(question):
            return " ".join((raw, *reversed(replies)))
        if not SCOPE_REPLY.match(question) or NEW_QUESTION.search(question) or len(question) > 120:
            break
        replies.append(raw)
    return None


HOTSPOT_RANKING = re.compile(
    r"\b(?:mais quentes|mais intens[oa]s|(?:maior|maiores) (?:frp|potencia radiativa)|"
    r"(?:frp|potencia radiativa) mais alt[ao]s?|top \d{1,2} (?:focos|pontos) (?:por|de) frp)\b"
)
REGION_MENTION = re.compile(
    r"\b(?:regiao|no|do|pelo) (nordeste|centro[- ]oeste|sudeste|norte|sul)\b"
)


IMPLICIT_METRIC = re.compile(
    r"\b(?:metricas|indicadores|panorama|analise|investigue|pico|contagem|total|media|mediana|"
    r"desvio padrao|evolucao|serie|ranking|compar\w*|previsao|projecao|estatisticas)\b"
)
ARCHIVE_AREA = re.compile(
    r"\b(?:argentina|bolivia|brasil|chile|colombia|equador|guiana|paraguai|peru|suriname|uruguai|venezuela|america do sul)\b"
)


OUTSIDE_DOMAIN = re.compile(
    r"\b(?:populacao|capital|economia|politica|futebol|clima|temperatura|previsao do tempo|motor)\b"
)


def wants_data(question: str, context: ConversationContext | None = None) -> bool:
    return (
        bool(
            POINT_TOPIC.search(question)
            or (HOTSPOT_RANKING.search(question) and (RAG_TOPIC.search(question) or PLACE.search(question) or context))
            or POINT_FOLLOWUP.fullmatch(question)
            or (REGION_MENTION.search(question) and IMPLICIT_METRIC.search(question))
            or (
                IMPLICIT_METRIC.search(question)
                and not OUTSIDE_DOMAIN.search(question)
                and (
                    ARCHIVE_AREA.search(question) or PLACE.search(question) or context
                    or re.search(r"\b(?:metricas|indicadores|estatisticas|panorama)(?: gerais)?$", question)
                )
            )
            or (
                RAG_TOPIC.search(question)
                and (DATA_ACTION.search(question) or DATA_VIEW.search(question))
            )
            or (
                IMPLICIT_DATA_VIEW.search(question)
                and YEAR.search(question)
            )
        )
        and not CONCEPT.match(question)
        and (not CREATIVE.match(question) or bool(DATA_VIEW.search(question)))
    )


def check_region(question: str, context: ConversationContext | None) -> bool:
    return bool(
        STATUS.fullmatch(question)
        or (context and TERRITORY_FOLLOWUP.fullmatch(question))
        or wants_points(question)
        or (PLACE.search(question) and wants_data(question))
        or (context and STATE_FOLLOWUP.fullmatch(question))
    )


def state_matches(raw: str, catalog: dict) -> list[dict]:
    question = question_text(raw)
    matches = []
    for item in catalog.get("states", ()):
        name = plain(item["name"])
        match = re.search(rf"\b{re.escape(name)}\b", question)
        if name == "para" and not re.search(
            r"\bpará\b|\b(?:no|do|estado de) para\b", raw, re.IGNORECASE
        ):
            match = None
        if not match:
            match = re.search(rf"\b{item['code']}\b", raw)
        if match:
            matches.append((match.start(), item))
    return [item for _, item in sorted(matches, key=lambda match: match[0])]


def regional_plan(
    raw: str, catalog: dict, context: ConversationContext | None
) -> tuple[QueryPlan | None, str | None]:
    question = question_text(raw)
    if not catalog or CURRENT.search(question):
        return None, None
    states = state_matches(raw, catalog)
    if not states:
        return None, None

    status = STATUS.fullmatch(question)
    if (
        status
        and len(states) == 1
        and status["place"] in {plain(states[0]["name"]), states[0]["code"].lower()}
    ):
        year = catalog["archive_year"]
        filters = {
            "country": "brasil",
            "state": states[0]["code"],
            "start_date": f"{year}-01-01",
            "end_date": f"{year}-12-31",
        }
        return ("resumir_deteccoes", filters), states[0]["name"]

    if (
        context
        and len(states) == 1
        and (followup := STATE_FOLLOWUP.fullmatch(question))
        and followup[1] in {plain(states[0]["name"]), states[0]["code"].lower()}
    ):
        values = context.parameters.model_dump()
        values.update(country="brasil", state=states[0]["code"], region=None, bbox=None)
        if "offset" in values:
            values["offset"] = 0
        return structured_plan(type(context.parameters).model_validate(values)), None

    if not wants_data(question) or re.search(
        r"\b(?:previsao|projecao|municipio|cidade|setor|bairro)\b", question
    ):
        return None, None
    filters = observation_filters(question, catalog["archive_year"])
    if filters is None:
        return None, None
    filters["country"] = "brasil"
    if len(states) == 2 and re.search(r"\bcompar\w*\b", question):
        return (
            "comparar_recortes",
            {
                "primeiro": {**filters, "state": states[0]["code"]},
                "segundo": {**filters, "state": states[1]["code"]},
            },
        ), None
    if len(states) != 1 or re.search(r"\bcompar\w*\b", question):
        return None, None
    filters["state"] = states[0]["code"]
    if group := re.search(
        r"\bpor (sensor|satelite|turno|hora|intensidade)\b", question
    ):
        return ("resumir_deteccoes", {**filters, "group_by": GROUPS[group[1]]}), None
    if re.search(r"\b(?:serie|evolucao|por mes|mensal|semanal|diari[ao])\b", question):
        filters["period"] = (
            "day"
            if re.search(r"\bdiari[ao]\b", question)
            else "week"
            if "semanal" in question
            else "month"
        )
        return ("consultar_serie", filters), None
    if "min_frp_mw" not in filters and re.search(
        r"\b(?:frp|potencia radiativa|mediana|percentil)\b", question
    ):
        return ("consultar_frp", {"recorte": filters}), None
    if re.search(r"\b(?:quantas?|quantos?|total|contagem)\b", question):
        return ("resumir_deteccoes", filters), None
    if re.search(r"\b(?:liste|registros|pontos)\b", question):
        return ("consultar_deteccoes", filters), None
    if re.search(r"\bgrafico\b", question) and not re.search(
        r"\bsem grafico\b", question
    ):
        return ("consultar_serie", filters), None
    return ("resumir_deteccoes", filters), None


def observation_filters(question: str, year: int) -> dict | None:
    years = set(YEAR.findall(question))
    if len(years) > 1 or (years and int(next(iter(years))) != year):
        return None
    date_values = ISO_DATE.findall(question)
    month_text = re.sub(r"\b[a-z]+\b", lambda match: MONTH_TYPOS.get(match[0], match[0]), question)
    months = set(MONTH_MENTION.findall(month_text))
    if len(date_values) > 2:
        return None
    if date_values:
        try:
            start, end = sorted(
                (
                    date.fromisoformat(date_values[0]),
                    date.fromisoformat(date_values[-1]),
                )
            )
        except ValueError:
            return None
        dates = {"start_date": start.isoformat(), "end_date": end.isoformat()}
    elif len(months) > 1:
        match = MONTH_RANGE.search(month_text)
        if not match or len(months) != 2:
            return None
        form, first, separator, last = match.groups()
        if MONTHS.index(first) > MONTHS.index(last) or (
            separator not in ({"e", "r"} if form == "entre" else {"a", "ate"})
        ):
            return None
        dates = {
            "start_date": month_dates(year, first)["start_date"],
            "end_date": month_dates(year, last)["end_date"],
        }
    else:
        dates = (
            month_dates(year, next(iter(months)))
            if months
            else {"start_date": f"{year}-01-01", "end_date": f"{year}-12-31"}
        )
    filters = dates
    sensors = set(re.findall(r"\b(?:viirs|modis)\b", question))
    if len(sensors) == 1:
        filters["sensor"] = next(iter(sensors))
    if re.search(r"\b(?:noturnas|a noite)\b", question):
        filters["daynight"] = "night"
    elif re.search(r"\b(?:diurnas|de dia)\b", question):
        filters["daynight"] = "day"
    minimum = MIN_FRP.search(question)
    if minimum:
        filters["min_frp_mw"] = float(minimum[1].replace(",", "."))
    if re.search(r"\b(?:abaixo de|entre(?: as)? coordenadas|nessas coordenadas|caixa geografica|bbox)\b", question) or (
        not minimum and re.search(r"\b(?:frp minima|acima de|maior que)\b", question)
    ):
        return None
    return filters


async def point_location(lookup: CountryLookup, raw: str, catalog: dict) -> dict | None:
    states = state_matches(raw, catalog)
    if len(states) == 1:
        return {"country": "brasil", "state": states[0]["code"]}
    if states:
        return None
    question = question_text(raw)
    if re.search(r"\bamerica do sul\b", question):
        return {"country": "all"}
    countries = {
        code
        for name, code in (await lookup()).items()
        if re.search(rf"\b{re.escape(name)}\b", question)
    }
    if len(countries) == 1:
        return {"country": countries.pop()}
    return None


async def points_plan(
    lookup: CountryLookup,
    history: list[dict],
    catalog: dict,
    context: ConversationContext | None,
    raw: str,
) -> QueryPlan | None:
    if "archive_year" not in catalog:
        return None
    question = question_text(raw)
    if re.search(r"\b(?:municipio|cidade|bairro)\b", question):
        return None
    filters = observation_filters(question, catalog["archive_year"])
    if filters is None:
        return None
    if location := await point_location(lookup, raw, catalog):
        return "consultar_deteccoes", {**filters, **location}
    if not (POINT_FOLLOWUP.fullmatch(question) or POINT_REFERENCE.search(question)):
        return None

    location = None
    for item in reversed(history[:-1]):
        if item["role"] == "user":
            location = await point_location(lookup, item["content"], catalog)
            if location is not None:
                break
    if context:
        previous = Scope.model_validate(context.parameters.model_dump()).model_dump(
            mode="json", exclude_none=True
        )
        same_place = location and all(
            previous.get(key) == location.get(key) for key in ("country", "state")
        )
        if same_place or (
            location is None
            and (
                previous["country"] != "all"
                or "state" in previous
                or "bbox" in previous
            )
        ):
            if CURRENT.search(question):
                previous.update(filters)
            return "consultar_deteccoes", previous
    return ("consultar_deteccoes", {**filters, **location}) if location else None
