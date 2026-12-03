import os
from datetime import date
from typing import Any

import httpx
from mcp.server.fastmcp.exceptions import ToolError

READ_ROUTES = frozenset(
    {
        "countries",
        "states",
        "archive",
        "fires",
        "summary",
        "activity",
        "forecast",
        "forecast/models",
    }
)


class DatasetApi:
    """Adaptador somente leitura para a API de dados do PrevIA."""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    async def get(
        self, route: str, **filters: str | date | float | None
    ) -> dict[str, Any]:
        if route not in READ_ROUTES:
            raise ToolError("Fonte de dados indisponível.")
        params = {
            name: value.isoformat() if isinstance(value, date) else value
            for name, value in filters.items()
            if value is not None
        }
        try:
            response = await self.client.get(route, params=params)
        except httpx.RequestError as error:
            raise ToolError("Não foi possível conectar à API do PrevIA.") from error

        if response.is_success:
            return response.json()
        if response.status_code in {400, 503}:
            raise ToolError(response.json()["error"]["message"])
        raise ToolError(f"A API do PrevIA retornou HTTP {response.status_code}.")


def dataset_client() -> httpx.AsyncClient:
    url = os.getenv("PREVIA_BACKEND_URL", "http://127.0.0.1:5000")
    return httpx.AsyncClient(
        base_url=f"{url.rstrip('/')}/api/", timeout=60, trust_env=False
    )
