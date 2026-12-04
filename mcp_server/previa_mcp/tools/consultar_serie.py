from typing import Any
from mcp.server.fastmcp import Context
from ..data.filters import Region, Bbox, Country, DayNight, EndDate, Limit, MinimumFRP, Offset, Period, Sensor, StartDate, State


async def consultar_serie(
    ctx: Context,
    period: Period = "month",
    country: Country = "all",
    state: State | None = None,
    sensor: Sensor = "all",
    start_date: StartDate = None,
    end_date: EndDate = None,
    bbox: Bbox | None = None,
    daynight: DayNight | None = None,
    min_frp_mw: MinimumFRP | None = None,
    limit: Limit = 12,
    offset: Offset = 0,
    region: Region | None = None,
) -> dict[str, Any]:
    """Consulte a evolução das detecções por dia, semana ou mês de 2025. Datas inclusivas em YYYY-MM-DD. Use offset para avançar na série."""
    result = await ctx.request_context.lifespan_context.get(
        "summary",
        country=country,
        state=state,
        region=region,
        sensor=sensor,
        start_date=start_date,
        end_date=end_date,
        bbox=bbox,
        daynight=daynight,
        min_frp_mw=min_frp_mw,
    )
    rows = result["series"][period]
    return {
        "filters": result["filters"],
        "period": period,
        "data": rows[offset : offset + limit],
        "pagination": {
            "limit": limit,
            "offset": offset,
            "total": len(rows),
            "has_more": offset + limit < len(rows),
        },
        "meta": result["meta"],
    }
