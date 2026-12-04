from typing import Any
from mcp.server.fastmcp import Context
from mcp.server.fastmcp.exceptions import ToolError
from ..assistant.validation import prompt_error
from ..data.observation_scope import ObservationScope, resolve_scope


async def validar_solicitacao(
    ctx: Context, prompt: str, recorte: ObservationScope | None = None
) -> dict[str, Any]:
    """Verifique texto e, se fornecido, o recorte antes de consultar o acervo."""
    if error := prompt_error(prompt):
        return {"allowed": False, "reason": error}
    if recorte is None:
        return {"allowed": True}
    try:
        filters = await resolve_scope(ctx.request_context.lifespan_context, recorte)
    except ToolError as error:
        return {"allowed": False, "reason": str(error)}
    return {"allowed": True, "filters": filters}
