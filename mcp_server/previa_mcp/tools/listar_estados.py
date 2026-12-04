from typing import Any
from mcp.server.fastmcp import Context


async def listar_estados(ctx: Context) -> dict[str, Any]:
    """Liste siglas das unidades federativas do Brasil e o ano do acervo local."""
    return await ctx.request_context.lifespan_context.get("states")
