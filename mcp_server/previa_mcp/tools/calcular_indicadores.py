from typing import Any
from mcp.server.fastmcp import Context
from ..data.filters import Grouping
from ..data.observation_scope import ObservationScope, resolve_scope
from .charts import chart


async def calcular_indicadores(
    ctx: Context,
    recorte: ObservationScope | None = None,
    group_by: Grouping | None = None,
) -> dict[str, Any]:
    """Calcule detecções, FRP em MW e dia de pico de todo o recorte. Use group_by para obter categorias."""
    api = ctx.request_context.lifespan_context
    filters = await resolve_scope(api, recorte)
    result = await api.get("summary", **filters)
    await ctx.report_progress(1, 2, "Dados agregados do recorte consultados.")
    data = {
        key: result[key]
        for key in ("total_detections", "total_frp_mw", "peak_day", "meta")
    }
    data["filters"] = {**filters, **result["filters"]}
    if group_by:
        key = f"by_{group_by}"
        data[key] = result.get(key, [])
    if not group_by and (series := result.get("series", {}).get("month")):
        data["charts"] = [chart(
            "Detecções por mês", "detections", "detecções",
            ((row["start_date"], row["detections"]) for row in series), kind="trend",
        )]
    return data
