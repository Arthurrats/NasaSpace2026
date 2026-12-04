from typing import Any

from mcp.server.fastmcp import Context

from ..data.observation_scope import ObservationScope
from .calcular_indicadores import calcular_indicadores


async def contar_por_satelite(ctx: Context, recorte: ObservationScope | None = None) -> dict[str, Any]:
    """Detecções por satélite em todo o recorte observado."""
    return await calcular_indicadores(ctx, recorte, group_by='satellite')
