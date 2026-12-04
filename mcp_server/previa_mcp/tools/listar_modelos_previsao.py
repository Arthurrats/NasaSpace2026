from typing import Any
from mcp.server.fastmcp import Context


async def listar_modelos_previsao(ctx: Context) -> dict[str, Any]:
    """Identifique os métodos, frequências e horizontes disponíveis para projeções."""
    return await ctx.request_context.lifespan_context.get("forecast/models")
