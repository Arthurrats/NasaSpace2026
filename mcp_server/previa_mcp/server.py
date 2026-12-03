import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse

from .assistant.api import assistant
from .data import tools
from .data.client import DatasetApi, dataset_client
from .rag.tools import buscar_no_acervo


@asynccontextmanager
async def lifespan(_: FastMCP) -> AsyncIterator[DatasetApi]:
    async with dataset_client() as client:
        yield DatasetApi(client)


mcp = FastMCP(
    "PrevIA",
    instructions="Consulte detecções de focos de calor dos satélites MODIS e VIIRS na América do Sul e analise os dados comforme o usuário desejar.",
    host=os.getenv("MCP_HOST", "127.0.0.1"),
    port=int(os.getenv("MCP_PORT", "8000")),
    stateless_http=True,
    json_response=True,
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


for tool in (
    tools.listar_paises,
    tools.listar_estados,
    buscar_no_acervo,
    tools.consultar_deteccoes,
    tools.resumir_deteccoes,
    tools.consultar_serie,
    tools.analisar_atividade,
    tools.consultar_frp,
    tools.comparar_recortes,
    tools.consultar_setores,
    tools.listar_modelos_previsao,
    tools.consultar_previsao,
):
    mcp.add_tool(tool, annotations=READ_ONLY)


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
