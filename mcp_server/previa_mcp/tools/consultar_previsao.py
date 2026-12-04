from typing import Annotated, Any, Literal
from mcp.server.fastmcp import Context
from pydantic import Field
from ..data.filters import Bbox, Country, Sensor


async def consultar_previsao(
    ctx: Context,
    country: Country = "all",
    sensor: Sensor = "all",
    year: Annotated[int, Field(ge=1000, le=9999)] | None = None,
    model: Literal[
        "holt_winters",
        "weekday_average",
        "weekly_naive",
        "seasonal_linear",
        "annual_naive",
    ]
    | None = None,
    horizon: Annotated[int, Field(ge=1, le=28)] | None = None,
    bbox: Bbox | None = None,
) -> dict[str, Any]:
    """Gere uma projeção exploratória a partir do histórico. As estimativas não são detecções observadas."""
    result = await ctx.request_context.lifespan_context.get(
        "forecast",
        country=country,
        sensor=sensor,
        year=year,
        model=model,
        horizon=horizon,
        bbox=bbox,
    )
    observed = result.get("observed", [])
    await ctx.report_progress(1, 2, f"{len(observed)} intervalos observados recuperados para a previsão.")
    return result
