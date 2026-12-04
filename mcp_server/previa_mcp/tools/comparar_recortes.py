import asyncio
from typing import Any
from mcp.server.fastmcp import Context
from ..data.filters import Scope


async def comparar_recortes(
    ctx: Context, primeiro: Scope, segundo: Scope
) -> dict[str, Any]:
    """Compare dois países, sensores, intervalos ou caixas geográficas com os mesmos indicadores."""
    api = ctx.request_context.lifespan_context
    results = await asyncio.gather(
        api.get("summary", **primeiro.model_dump()),
        api.get("summary", **segundo.model_dump()),
    )
    await ctx.report_progress(1, 2, "Totais dos dois recortes consultados.")
    fields = ("filters", "total_detections", "total_frp_mw", "peak_day")
    return {"areas": [{key: result[key] for key in fields} for result in results]}
