from typing import Any
from mcp.server.fastmcp import Context
from ..data.filters import Scope


async def consultar_frp(ctx: Context, recorte: Scope | None = None) -> dict[str, Any]:
    """Consulte a distribuição da potência radiativa do fogo no acervo observado, em MW."""
    result = await ctx.request_context.lifespan_context.get(
        "summary", **(recorte or Scope()).model_dump()
    )
    data = {
        key: result[key]
        for key in ("filters", "total_frp_mw", "frp_distribution", "by_frp_band")
    }
    distribution = data["frp_distribution"]
    samples = distribution["samples"]
    distribution["average_mw"] = data["total_frp_mw"] / samples if samples else None
    await ctx.report_progress(1, 2, f"{samples} medições válidas de FRP consultadas.")
    return data
