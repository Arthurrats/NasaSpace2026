import os

import httpx


def ollama_client(timeout: float) -> httpx.AsyncClient:
    url = os.getenv("PREVIA_OLLAMA_URL", "http://127.0.0.1:11435")
    return httpx.AsyncClient(
        base_url=f"{url.rstrip('/')}/api/", timeout=timeout, trust_env=False
    )
