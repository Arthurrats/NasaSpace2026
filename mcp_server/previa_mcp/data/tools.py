import asyncio
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import Context
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field

from .filters import (
    Bbox,
    Country,
    DayNight,
    EndDate,
    Grouping,
    Limit,
    MinimumFRP,
    Offset,
    Period,
    Scope,
    Sensor,
    StartDate,
    State,
)


async def listar_paises(ctx: Context) -> dict[str, Any]:
    """Liste os países e seus identificadores para os filtros de consulta."""
    return await ctx.request_context.lifespan_context.get("countries")


async def listar_estados(ctx: Context) -> dict[str, Any]:
    """Liste siglas das unidades federativas do Brasil e o ano do acervo local."""
    return await ctx.request_context.lifespan_context.get("states")


async def consultar_deteccoes(
    ctx: Context,
    country: Country = "all",
    state: State | None = None,
    sensor: Sensor = "all",
    start_date: StartDate = None,
    end_date: EndDate = None,
    bbox: Bbox | None = None,
    daynight: DayNight | None = None,
    min_frp_mw: MinimumFRP | None = None,
    limit: Limit = 5,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Busque registros recentes e contagem total no acervo de 2025. Datas inclusivas em YYYY-MM-DD. Cada registro inclui coordenadas, satélite e potência em MW."""
    return await ctx.request_context.lifespan_context.get(
        "fires",
        country=country,
        state=state,
        sensor=sensor,
        start_date=start_date,
        end_date=end_date,
        bbox=bbox,
        daynight=daynight,
        min_frp_mw=min_frp_mw,
        limit=limit,
        offset=offset,
    )


async def resumir_deteccoes(
    ctx: Context,
    country: Country = "all",
    state: State | None = None,
    sensor: Sensor = "all",
    start_date: StartDate = None,
    end_date: EndDate = None,
    bbox: Bbox | None = None,
    daynight: DayNight | None = None,
    min_frp_mw: MinimumFRP | None = None,
    group_by: Grouping | None = None,
) -> dict[str, Any]:
    """Calcule o total de detecções, potência em MW e dia de pico no acervo de 2025. Aceita agrupamento e datas inclusivas em YYYY-MM-DD."""
    result = await ctx.request_context.lifespan_context.get(
        "summary",
        country=country,
        state=state,
        sensor=sensor,
        start_date=start_date,
        end_date=end_date,
        bbox=bbox,
        daynight=daynight,
        min_frp_mw=min_frp_mw,
    )
    summary = {
        key: result[key]
        for key in (
            "filters",
            "total_detections",
            "total_frp_mw",
            "peak_day",
            "meta",
        )
    }
    if group_by is not None:
        summary[f"by_{group_by}"] = result[f"by_{group_by}"]
    return summary


async def consultar_serie(
    ctx: Context,
    period: Period = "month",
    country: Country = "all",
    state: State | None = None,
    sensor: Sensor = "all",
    start_date: StartDate = None,
    end_date: EndDate = None,
    bbox: Bbox | None = None,
    daynight: DayNight | None = None,
    min_frp_mw: MinimumFRP | None = None,
    limit: Limit = 12,
    offset: Offset = 0,
) -> dict[str, Any]:
    """Consulte a evolução das detecções por dia, semana ou mês de 2025. Datas inclusivas em YYYY-MM-DD. Use offset para avançar na série."""
    result = await ctx.request_context.lifespan_context.get(
        "summary",
        country=country,
        state=state,
        sensor=sensor,
        start_date=start_date,
        end_date=end_date,
        bbox=bbox,
        daynight=daynight,
        min_frp_mw=min_frp_mw,
    )
    rows = result["series"][period]
    return {
        "filters": result["filters"],
        "period": period,
        "data": rows[offset : offset + limit],
        "pagination": {
            "limit": limit,
            "offset": offset,
            "total": len(rows),
            "has_more": offset + limit < len(rows),
        },
        "meta": result["meta"],
    }


async def analisar_atividade(
    ctx: Context,
    country: Country = "all",
    sensor: Sensor = "all",
    year: Annotated[int, Field(ge=1000, le=9999)] | None = None,
    bbox: Bbox | None = None,
) -> dict[str, Any]:
    """Consulte os anos disponíveis, totais mensais, picos e meses críticos para um recorte. Sem ano explícito, consulte o último ano disponível."""
    result = await ctx.request_context.lifespan_context.get(
        "activity",
        country=country,
        sensor=sensor,
        year=year,
        bbox=bbox,
    )
    return {
        key: result[key]
        for key in (
            "year",
            "available_years",
            "baseline_years",
            "total_detections",
            "months",
        )
    }


async def consultar_frp(ctx: Context, recorte: Scope | None = None) -> dict[str, Any]:
    """Consulte a distribuição da potência radiativa do fogo no acervo observado, em MW."""
    result = await ctx.request_context.lifespan_context.get(
        "summary", **(recorte or Scope()).model_dump()
    )
    return {
        key: result[key]
        for key in ("filters", "total_frp_mw", "frp_distribution", "by_frp_band")
    }


async def comparar_recortes(
    ctx: Context, primeiro: Scope, segundo: Scope
) -> dict[str, Any]:
    """Compare dois países, sensores, intervalos ou caixas geográficas com os mesmos indicadores."""
    api = ctx.request_context.lifespan_context
    results = await asyncio.gather(
        api.get("summary", **primeiro.model_dump()),
        api.get("summary", **segundo.model_dump()),
    )
    fields = ("filters", "total_detections", "total_frp_mw", "peak_day")
    return {"areas": [{key: result[key] for key in fields} for result in results]}


async def consultar_setores(
    ctx: Context,
    country: Country,
    sensor: Sensor = "all",
    start_date: StartDate = None,
    end_date: EndDate = None,
    bbox: Bbox | None = None,
    daynight: DayNight | None = None,
    min_frp_mw: MinimumFRP | None = None,
) -> dict[str, Any]:
    """Compare os nove setores geográficos de um país por detecções, dias ativos e FRP."""
    if country.strip().lower() == "all":
        raise ToolError("Selecione um país para consultar setores.")
    result = await ctx.request_context.lifespan_context.get(
        "summary",
        country=country,
        sensor=sensor,
        start_date=start_date,
        end_date=end_date,
        bbox=bbox,
        daynight=daynight,
        min_frp_mw=min_frp_mw,
    )
    return {"filters": result["filters"], "data": result["by_sector"]}


async def listar_modelos_previsao(ctx: Context) -> dict[str, Any]:
    """Identifique os métodos, frequências e horizontes disponíveis para projeções."""
    return await ctx.request_context.lifespan_context.get("forecast/models")


async def consultar_previsao(
    ctx: Context,
    country: Country = "all",
    sensor: Sensor = "all",
    year: Annotated[int, Field(ge=1000, le=9999)] | None = None,
    model: Literal[
        "holt_winters",
        "weekday_average",
        "weekly_naive",
        "seasonal_linear",
        "annual_naive",
    ]
    | None = None,
    horizon: Annotated[int, Field(ge=1, le=28)] | None = None,
    bbox: Bbox | None = None,
) -> dict[str, Any]:
    """Gere uma projeção exploratória a partir do histórico. As estimativas não são detecções observadas."""
    return await ctx.request_context.lifespan_context.get(
        "forecast",
        country=country,
        sensor=sensor,
        year=year,
        model=model,
        horizon=horizon,
        bbox=bbox,
    )
