from typing import Any
from mcp.server.fastmcp import Context
from ..data.filters import Region, Bbox, Country, DayNight, EndDate, Limit, MinimumFRP, Offset, Sensor, StartDate, State


async def consultar_deteccoes(
    ctx: Context,
    country: Country = "all",
    state: State | None = None,
    sensor: Sensor = "all",
    start_date: StartDate = None,
    end_date: EndDate = None,
    bbox: Bbox | None = None,
    daynight: DayNight | None = None,
    min_frp_mw: MinimumFRP | None = None,
    limit: Limit = 5,
    offset: Offset = 0,
    region: Region | None = None,
) -> dict[str, Any]:
    """Busque registros recentes e contagem total no acervo de 2025. Datas inclusivas em YYYY-MM-DD. Cada registro inclui coordenadas, satélite e potência em MW."""
    return await ctx.request_context.lifespan_context.get(
        "fires",
        country=country,
        state=state,
        region=region,
        sensor=sensor,
        start_date=start_date,
        end_date=end_date,
        bbox=bbox,
        daynight=daynight,
        min_frp_mw=min_frp_mw,
        limit=limit,
        offset=offset,
    )
