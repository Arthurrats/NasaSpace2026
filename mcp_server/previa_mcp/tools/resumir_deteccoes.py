from typing import Any
from mcp.server.fastmcp import Context
from ..data.filters import Region, Bbox, Country, DayNight, EndDate, Grouping, MinimumFRP, Sensor, StartDate, State
from .charts import chart


async def resumir_deteccoes(
    ctx: Context,
    country: Country = "all",
    state: State | None = None,
    sensor: Sensor = "all",
    start_date: StartDate = None,
    end_date: EndDate = None,
    bbox: Bbox | None = None,
    daynight: DayNight | None = None,
    min_frp_mw: MinimumFRP | None = None,
    group_by: Grouping | None = None,
    region: Region | None = None,
) -> dict[str, Any]:
    """Calcule o total de detecções, potência em MW e dia de pico no acervo de 2025. Aceita agrupamento e datas inclusivas em YYYY-MM-DD."""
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
    summary = {
        key: result[key]
        for key in (
            "filters",
            "total_detections",
            "total_frp_mw",
            "peak_day",
            "meta",
        )
    }
    if group_by is not None:
        summary[f"by_{group_by}"] = result[f"by_{group_by}"]
    if not group_by and (series := result.get("series", {}).get("month")):
        summary["charts"] = [chart(
            "Detecções por mês", "detections", "detecções",
            ((row["start_date"], row["detections"]) for row in series), kind="trend",
        )]
    return summary
