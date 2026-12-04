from typing import Any

from mcp.server.fastmcp import Context

from ..data.filters import Period
from ..data.observation_scope import ObservationScope
from ..data.specialized import calculate_statistics


async def maximo_deteccoes(
    ctx: Context, recorte: ObservationScope | None = None, period: Period = "day"
) -> dict[str, Any]:
    """Maior contagem por intervalo calculado sobre os intervalos do recorte, incluindo contagens zero."""
    return await calculate_statistics(ctx, recorte, period, statistic='maximo_deteccoes')
