from statistics import mean
from typing import Annotated, Any

from mcp.server.fastmcp import Context
from pydantic import Field

from ..data.filters import Period
from ..data.observation_scope import ObservationScope
from .preparar_grafico import preparar_grafico


async def media_movel_deteccoes(
    ctx: Context,
    recorte: ObservationScope | None = None,
    period: Period = "day",
    window: Annotated[int, Field(ge=2, le=90)] = 7,
) -> dict[str, Any]:
    """Suavize a série com média móvel de janela completa, sem estimar datas futuras."""
    result = await preparar_grafico(ctx, recorte, period=period)
    rows = result["data"]
    await ctx.report_progress(1, 2, f"{len(rows)} intervalos consultados.")
    values = [row["detections"] for row in rows]
    data = [
        {**row, "detections": round(mean(values[index - window + 1 : index + 1]), 2)}
        for index, row in enumerate(rows)
        if index >= window - 1
    ]
    return {
        "filters": result["filters"],
        "period": period,
        "window": window,
        "intervals": len(rows),
        "data": data,
    }
