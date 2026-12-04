import asyncio
from typing import Annotated, Any

from mcp.server.fastmcp import Context
from pydantic import Field

from ..data.observation_scope import ObservationScope, resolve_scope


async def comparar_multiplos_recortes(
    ctx: Context, recortes: Annotated[list[ObservationScope], Field(min_length=2, max_length=5)],
) -> dict[str, Any]:
    """Compare de dois a cinco recortes com países, UFs, regiões, sensores e períodos independentes."""
    api = ctx.request_context.lifespan_context
    filters = await asyncio.gather(*(resolve_scope(api, scope) for scope in recortes))
    results = await asyncio.gather(*(api.get("summary", **scope) for scope in filters))
    await ctx.report_progress(1, 2, f"{len(results)} recortes consultados.")
    return {
        "areas": [
            {
                "filters": {**scope, **result["filters"]},
                "total_detections": result["total_detections"],
                "total_frp_mw": result["total_frp_mw"],
                "peak_day": result["peak_day"],
            }
            for scope, result in zip(filters, results)
        ],
    }
