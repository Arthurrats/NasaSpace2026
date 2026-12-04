import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse

from .assistant.api import assistant
from .data.client import DatasetApi, dataset_client
from .tools.charts import with_charts
from .tools.registry import TOOLS


@asynccontextmanager
async def lifespan(_: FastMCP) -> AsyncIterator[DatasetApi]:
    async with dataset_client() as client:
        yield DatasetApi(client)


mcp = FastMCP(
    "PrevIA",
    instructions=(
        "Consulte detecções históricas de focos de calor do PrevIA. "
        "Use filtrar_deteccoes para conferir um recorte, requisitar_deteccoes para registros, "
        "calcular_indicadores para totais e preparar_grafico para séries ou categorias. "
        "Para continuar uma consulta de registros, mantenha o recorte e use next_offset."
    ),
    host=os.getenv("MCP_HOST", "127.0.0.1"),
    port=int(os.getenv("MCP_PORT", "8000")),
    stateless_http=True,
    json_response=False,
    lifespan=lifespan,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["127.0.0.1:*", "localhost:*", "[::1]:*", "mcp:*"],
    ),
)
READ_ONLY = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, openWorldHint=False
)


@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


mcp.custom_route("/api/assistant", methods=["POST"])(assistant)


for tool in TOOLS:
    mcp.add_tool(with_charts(tool), annotations=READ_ONLY, structured_output=True)


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
