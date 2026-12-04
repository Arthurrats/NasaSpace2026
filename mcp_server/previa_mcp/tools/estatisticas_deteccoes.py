from typing import Any, Literal

from mcp.server.fastmcp import Context

from ..data.filters import Period
from ..data.observation_scope import ObservationScope
from ..data.specialized import calculate_statistics


async def estatisticas_deteccoes(
    ctx: Context, recorte: ObservationScope | None = None, period: Period = "day",
    statistics: list[Literal[
        "media_deteccoes", "mediana_deteccoes", "desvio_padrao_deteccoes",
        "minimo_deteccoes", "maximo_deteccoes", "intervalos_ativos",
    ]] | None = None,
) -> dict[str, Any]:
    """Estatísticas de detecções calculado sobre os intervalos do recorte, incluindo contagens zero."""
    return await calculate_statistics(ctx, recorte, period, statistics=statistics)
