from typing import Annotated, Any
from mcp.server.fastmcp import Context
from pydantic import Field
from ..data.filters import Bbox, Country, Sensor


async def analisar_atividade(
    ctx: Context,
    country: Country = "all",
    sensor: Sensor = "all",
    year: Annotated[int, Field(ge=1000, le=9999)] | None = None,
    bbox: Bbox | None = None,
) -> dict[str, Any]:
    """Consulte os anos disponíveis, totais mensais, picos e meses críticos para um recorte. Sem ano explícito, consulte o último ano disponível."""
    result = await ctx.request_context.lifespan_context.get(
        "activity",
        country=country,
        sensor=sensor,
        year=year,
        bbox=bbox,
    )
    return {
        key: result[key]
        for key in (
            "year",
            "available_years",
            "baseline_years",
            "total_detections",
            "months",
        )
    }
