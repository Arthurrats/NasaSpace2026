from typing import Any

from mcp.server.fastmcp import Context

from ..data.observation_scope import ObservationScope
from .preparar_grafico import preparar_grafico


async def serie_semanal_deteccoes(ctx: Context, recorte: ObservationScope | None = None) -> dict[str, Any]:
    """Série semanal de detecções com os intervalos do recorte observado."""
    return await preparar_grafico(ctx, recorte, period='week')
