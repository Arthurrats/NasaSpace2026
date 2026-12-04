import asyncio
from typing import Annotated, Any
import httpx
from mcp.server.fastmcp import Context
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field
from ..data.filters import Country, Sensor
from ..rag.index import rag_enabled, vector_index


async def buscar_no_acervo(
    ctx: Context,
    query: Annotated[str, Field(min_length=2, max_length=1600)],
    country: Country | None = None,
    sensor: Sensor | None = None,
    year: Annotated[int, Field(ge=1000, le=9999)] | None = None,
    month: Annotated[int, Field(ge=1, le=12)] | None = None,
    limit: Annotated[int, Field(ge=1, le=8)] = 4,
) -> dict[str, Any]:
    """Recupere semanticamente resumos do acervo Parquet por país, sensor, ano e mês, com a fonte GET original."""
    if not rag_enabled():
        return {"status": "disabled", "matches": []}
    try:
        async with asyncio.timeout(18), vector_index() as index:
            return await index.search(
                ctx.request_context.lifespan_context,
                query,
                limit,
                country=None if country == "all" else country,
                sensor=None if sensor == "all" else sensor,
                year=year,
                month=month,
            )
    except (httpx.HTTPError, TimeoutError, ToolError, RuntimeError):
        return {"status": "unavailable", "matches": []}
