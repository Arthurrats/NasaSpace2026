from typing import Any
from mcp.server.fastmcp import Context
from mcp.server.fastmcp.exceptions import ToolError
from ..data.filters import Bbox, Country, DayNight, EndDate, MinimumFRP, Sensor, StartDate


async def consultar_setores(
    ctx: Context,
    country: Country,
    sensor: Sensor = "all",
    start_date: StartDate = None,
    end_date: EndDate = None,
    bbox: Bbox | None = None,
    daynight: DayNight | None = None,
    min_frp_mw: MinimumFRP | None = None,
) -> dict[str, Any]:
    """Compare os nove setores geográficos de um país por detecções, dias ativos e FRP."""
    if country.strip().lower() == "all":
        raise ToolError("Selecione um país para consultar setores.")
    result = await ctx.request_context.lifespan_context.get(
        "summary",
        country=country,
        sensor=sensor,
        start_date=start_date,
        end_date=end_date,
        bbox=bbox,
        daynight=daynight,
        min_frp_mw=min_frp_mw,
    )
    return {"filters": result["filters"], "data": result["by_sector"]}
