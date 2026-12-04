from typing import Any
from mcp.server.fastmcp import Context
from ..data.observation_scope import ObservationScope, resolve_scope


async def filtrar_deteccoes(
    ctx: Context, recorte: ObservationScope | None = None
) -> dict[str, Any]:
    """Valide e normalize país, UF, sensor, datas, caixa geográfica, turno e FRP mínima."""
    return {"filters": await resolve_scope(ctx.request_context.lifespan_context, recorte)}
