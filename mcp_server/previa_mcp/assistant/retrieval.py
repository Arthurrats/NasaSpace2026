import re

from ..data.calendar import MONTHS
from .query_plan import CountryLookup, plain

RAG_TOPIC = re.compile(
    r"\b(?:acervo\b|previa\b|detec|foco|modis\b|viirs\b|sateli|queimada|incendio|frp\b)"
)
RAG_REQUEST = re.compile(
    r"^(?:busque|encontre|procure|pesquise) .*\b(?:acervo|previa)\b"
)
EXACT = re.compile(r"\b(?:total|quantos|quantas|contagem|compare|comparar|liste)\b")
REFERENCE = re.compile(r"\[(\d{1,2})\]")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


async def retrieval_filters(question: str, lookup: CountryLookup) -> dict:
    question = plain(question)
    countries = {
        code
        for name, code in (await lookup()).items()
        if re.search(rf"\b{re.escape(name)}\b", question)
    }
    sensors = set(re.findall(r"\b(?:modis|viirs)\b", question))
    years = set(re.findall(r"\b(?:19|20)\d{2}\b", question))
    months = {
        number
        for number, name in enumerate(MONTHS, 1)
        if re.search(rf"\b{name}\b", question)
    }
    filters = {
        key: next(iter(values))
        for key, values in (
            ("country", countries),
            ("sensor", sensors),
            ("month", months),
        )
        if len(values) == 1
    }
    if len(years) == 1:
        filters["year"] = int(next(iter(years)))
    return filters


def grounded_text(text: str, sources: list[dict]) -> str | None:
    if not text or len(text) > 1600:
        return None
    references = {int(value) for value in REFERENCE.findall(text)}
    if not references or any(
        number < 1 or number > len(sources) for number in references
    ):
        return None
    cited = " ".join(sources[number - 1]["text"] for number in references)
    numbers = lambda value: {
        number.replace(",", ".") for number in NUMBER.findall(value)
    }
    if numbers(REFERENCE.sub("", text)) <= numbers(cited):
        return text
    return None
