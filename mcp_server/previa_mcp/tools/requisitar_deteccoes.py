from typing import Any
from mcp.server.fastmcp import Context
from mcp.server.fastmcp.exceptions import ToolError
from ..data.filters import Offset, RecordLimit
from ..data.observation_scope import ObservationScope, RECORD_PAGE, resolve_scope


async def requisitar_deteccoes(
    ctx: Context,
    recorte: ObservationScope | None = None,
    limit: RecordLimit = 25,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Busque até 200 registros por chamada, em lotes de 50. Use next_offset com o mesmo recorte para continuar."""
    api = ctx.request_context.lifespan_context
    filters = await resolve_scope(api, recorte)
    rows = []
    total = None
    while len(rows) < limit:
        first = offset + len(rows)
        batch = min(RECORD_PAGE, limit - len(rows))
        result = await api.get("fires", **filters, limit=batch, offset=first)
        page = result["pagination"]
        if total is None:
            total = page["total"]
        if (
            page["offset"] != first
            or page["limit"] != batch
            or page["total"] != total
            or len(result["data"]) != min(batch, max(0, total - first))
        ):
            raise ToolError("A paginação do acervo mudou durante a consulta. Tente novamente.")
        rows.extend(result["data"])
        if first + batch >= total:
            break
    next_offset = offset + len(rows) if offset + len(rows) < total else None
    return {
        "filters": filters,
        "data": rows,
        "pagination": {
            "limit": limit,
            "offset": offset,
            "total": total,
            "has_more": next_offset is not None,
            "next_offset": next_offset,
        },
        "meta": result["meta"],
    }
