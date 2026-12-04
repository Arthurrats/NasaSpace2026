from typing import Any

from mcp.server.fastmcp import Context

from ..data.filters import Limit, Offset
from ..data.observation_scope import ObservationScope, resolve_scope


async def pontos_maior_frp(
    ctx: Context, recorte: ObservationScope | None = None, limit: Limit = 5, offset: Offset = 0,
) -> dict[str, Any]:
    """Liste as detecções de maior potência radiativa (FRP em MW) no recorte inteiro, com data e coordenadas."""
    api = ctx.request_context.lifespan_context
    filters = await resolve_scope(api, recorte)
    result = await api.get("fires", **filters, order="frp", limit=limit, offset=offset)
    return {**result, "filters": filters}
