from statistics import mean, median, pstdev

from mcp.server.fastmcp import Context

from ..tools.preparar_grafico import preparar_grafico
from .filters import Period
from .observation_scope import ObservationScope

BREAKDOWNS = {
    "country": ("contar_por_pais", "Detecções por país"),
    "sensor": ("contar_por_sensor", "Detecções por sensor"),
    "satellite": ("contar_por_satelite", "Detecções por satélite"),
    "intensity": ("contar_por_intensidade", "Detecções por intensidade"),
    "daynight": ("contar_por_turno", "Detecções por turno"),
    "hour": ("contar_por_hora_utc", "Detecções por hora UTC"),
}
SERIES = {
    "day": ("serie_diaria_deteccoes", "Série diária de detecções"),
    "week": ("serie_semanal_deteccoes", "Série semanal de detecções"),
    "month": ("serie_mensal_deteccoes", "Série mensal de detecções"),
}
STATISTICS = {
    "media_deteccoes": ("Média por intervalo", lambda values: round(mean(values), 2)),
    "mediana_deteccoes": ("Mediana por intervalo", median),
    "desvio_padrao_deteccoes": ("Desvio padrão populacional", lambda values: round(pstdev(values), 2)),
    "minimo_deteccoes": ("Menor contagem por intervalo", min),
    "maximo_deteccoes": ("Maior contagem por intervalo", max),
    "intervalos_ativos": ("Intervalos com detecções", lambda values: sum(value > 0 for value in values)),
}

async def calculate_statistics(
    ctx: Context, recorte: ObservationScope | None, period: Period, *, statistic: str | None = None, statistics: list[str] | None = None
) -> dict:
    keys = [statistic] if statistic else statistics or STATISTICS
    selected = [STATISTICS[key] for key in dict.fromkeys(keys)]
    result = await preparar_grafico(ctx, recorte, period=period)
    values = [row["detections"] for row in result["data"]]
    await ctx.report_progress(1, 2, f"{len(values)} intervalos consultados.")
    return {
        "filters": result["filters"],
        "period": period,
        "intervals": len(values),
        "total_detections": sum(values),
        "indicators": [
            {"label": label, "value": calculate(values) if values else None}
            for label, calculate in selected
        ],
    }


STATISTIC_VIEWS = {
    **{name: (label, ("metrics",)) for name, (label, _) in STATISTICS.items()},
    "estatisticas_deteccoes": ("Estatísticas de detecções", ("metrics",)),
    "media_movel_deteccoes": ("Média móvel de detecções", ("trend", "table")),
}
