from typing import Any
from mcp.server.fastmcp import Context
from mcp.server.fastmcp.exceptions import ToolError
from ..data.filters import Grouping, Offset, Period, SeriesLimit
from ..data.observation_scope import Metric, ObservationScope, resolve_scope


async def preparar_grafico(
    ctx: Context,
    recorte: ObservationScope | None = None,
    period: Period = "month",
    group_by: Grouping | None = None,
    metric: Metric = "detections",
    limit: SeriesLimit = 366,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Prepare pontos de um gráfico de série ou, com group_by, barras por categoria. Use metric=frp_mw para potência."""
    if group_by and metric == "frp_mw" and group_by not in {"country", "sensor"}:
        raise ToolError("A FRP por categoria está disponível por país ou sensor.")
    api = ctx.request_context.lifespan_context
    filters = await resolve_scope(api, recorte)
    result = await api.get("summary", **filters)
    if group_by:
        label = "period" if group_by == "daynight" else group_by
        rows = sorted(
            result.get(f"by_{group_by}", []),
            key=lambda row: row[metric],
            reverse=True,
        )
    else:
        label = "start_date"
        rows = result["series"][period]
    page = rows[offset : offset + limit]
    next_offset = offset + len(page) if offset + len(page) < len(rows) else None
    return {
        "filters": {**filters, **result["filters"]},
        "data": page,
        "period": period if not group_by else None,
        "pagination": {
            "limit": limit,
            "offset": offset,
            "total": len(rows),
            "has_more": next_offset is not None,
            "next_offset": next_offset,
        },
        "chart": {
            "type": "bars" if group_by else "trend",
            "metric": metric,
            "unit": "MW" if metric == "frp_mw" else "detecções",
            "points": [{"label": str(row[label]), "value": row[metric]} for row in page],
        },
        "meta": result["meta"],
    }
