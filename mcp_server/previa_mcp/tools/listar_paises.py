from typing import Any
from mcp.server.fastmcp import Context


async def listar_paises(ctx: Context) -> dict[str, Any]:
    """Liste os países e seus identificadores para os filtros de consulta."""
    return await ctx.request_context.lifespan_context.get("countries")
