import asyncio
from datetime import date
from typing import Literal

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import ConfigDict, field_validator

from .client import DatasetApi
from .filters import Scope

Metric = Literal["detections", "frp_mw"]
RECORD_PAGE = 50


class ObservationScope(Scope):
    model_config = ConfigDict(extra="forbid")

    @field_validator("bbox")
    @classmethod
    def geographic_box(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            west, south, east, north = map(float, value.split(","))
        except ValueError as error:
            raise ValueError("Use bbox no formato oeste,sul,leste,norte.") from error
        width = east - west if east >= west else east + 360 - west
        if not (
            -180 <= west <= 180
            and -180 <= east <= 180
            and -90 <= south < north <= 90
            and width > 0
        ):
            raise ValueError("Use coordenadas válidas e uma caixa geográfica com área positiva.")
        return ",".join(str(coordinate) for coordinate in (west, south, east, north))


async def resolve_scope(api: DatasetApi, scope: ObservationScope | None) -> dict:
    scope = scope or ObservationScope()
    fields = scope.model_dump(mode="json", exclude_none=True)
    country = scope.country.strip().casefold()
    if country == "all":
        coverage = await api.get("states")
    else:
        coverage, catalog = await asyncio.gather(api.get("states"), api.get("countries"))
        countries = {
            value.casefold(): row["id"]
            for row in catalog["countries"]
            for value in (row["id"], row["name"])
        }
        if country not in countries:
            raise ToolError("País indisponível no acervo. Use listar_paises para ver os identificadores.")
        country = countries[country]
    if scope.region:
        if country not in {"all", "brasil"}:
            raise ToolError("O filtro de região exige um recorte no Brasil.")
        country = "brasil"
    if scope.state:
        if country not in {"all", "brasil"}:
            raise ToolError("O filtro de UF exige um recorte no Brasil.")
        if scope.state not in {row["code"] for row in coverage["states"]}:
            raise ToolError("UF indisponível no acervo. Use listar_estados para ver as siglas.")
        country = "brasil"

    year = coverage["archive_year"]
    start, end = date(year, 1, 1), date(year, 12, 31)
    if any(
        bound is not None and not start <= bound <= end
        for bound in (scope.start_date, scope.end_date)
    ):
        raise ToolError(
            f"O acervo de detecções consultável cobre {year}. Escolha datas desse ano."
        )
    return {
        **fields,
        "country": country,
        "start_date": (scope.start_date or start).isoformat(),
        "end_date": (scope.end_date or end).isoformat(),
    }
