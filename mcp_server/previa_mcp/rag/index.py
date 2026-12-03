import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from hashlib import sha256

import httpx

from ..data.client import DatasetApi
from ..ollama import ollama_client

ALIAS = "previa_acervo"
INDEX_SCHEMA = "1"


def embedding_model() -> str:
    model = os.getenv("OLLAMA_EMBED_MODEL", "qwen3-embedding:0.6b")
    return model if ":" in model.rsplit("/", 1)[-1] else model + ":latest"


class VectorIndex:
    def __init__(self, vectors: httpx.AsyncClient, ollama: httpx.AsyncClient):
        self.vectors = vectors
        self.ollama = ollama
        self.model = embedding_model()

    async def request(self, method: str, path: str, **kwargs):
        response = await self.vectors.request(method, path, **kwargs)
        response.raise_for_status()
        return response.json()["result"]

    async def active(self) -> str | None:
        result = await self.request("GET", "aliases")
        return next(
            (
                item["collection_name"]
                for item in result["aliases"]
                if item["alias_name"] == ALIAS
            ),
            None,
        )

    async def fingerprint(self, revision: str) -> str:
        response = await self.ollama.get("tags")
        response.raise_for_status()
        digest = next(
            (
                item["digest"]
                for item in response.json()["models"]
                if item["name"] == self.model
            ),
            None,
        )
        if not digest:
            raise RuntimeError(f"Modelo de embeddings indisponível: {self.model}")
        key = sha256(
            f"{INDEX_SCHEMA}:{revision}:{self.model}:{digest}".encode()
        ).hexdigest()[:20]
        return f"{ALIAS}_{key}_"

    async def embed(self, texts: list[str]) -> list[list[float]]:
        response = await self.ollama.post(
            "embed",
            json={
                "model": self.model,
                "input": texts,
                "truncate": False,
                "keep_alive": "2m",
            },
        )
        response.raise_for_status()
        vectors = response.json()["embeddings"]
        if len(vectors) != len(texts) or not all(vectors):
            raise RuntimeError("O Ollama retornou embeddings incompletos.")
        return vectors

    async def publish(self, collection: str, active: str | None) -> None:
        actions = [{"delete_alias": {"alias_name": ALIAS}}] if active else []
        actions.append(
            {"create_alias": {"alias_name": ALIAS, "collection_name": collection}}
        )
        await self.request("POST", "collections/aliases", json={"actions": actions})

    async def search(self, api: DatasetApi, query: str, limit: int, **filters) -> dict:
        active = await self.active()
        if not active:
            return {"status": "not_ready", "matches": []}
        manifest = await api.get("archive")
        prefix = await self.fingerprint(manifest["revision"])
        if not active.startswith(prefix):
            return {"status": "stale", "matches": []}
        if self.model.startswith("qwen3-embedding:"):
            query = (
                "Instruct: Retrieve passages about observed satellite fire detections that answer the question.\nQuery: "
                + query
            )
        (vector,) = await self.embed([query])
        conditions = [
            {"key": name, "match": {"value": value}}
            for name, value in filters.items()
            if value is not None
        ]
        points = await self.request(
            "POST",
            f"collections/{active}/points/query",
            json={
                "query": vector,
                "limit": limit,
                "with_payload": True,
                "filter": {"must": conditions},
            },
        )
        return {
            "status": "ready",
            "matches": [
                {
                    "id": point["id"],
                    "score": round(point["score"], 4),
                    **point["payload"],
                }
                for point in points["points"]
            ],
        }


def rag_enabled() -> bool:
    return bool(os.getenv("PREVIA_QDRANT_URL"))


@asynccontextmanager
async def vector_index() -> AsyncIterator[VectorIndex]:
    url = os.environ["PREVIA_QDRANT_URL"]
    async with (
        httpx.AsyncClient(
            base_url=url.rstrip("/") + "/", timeout=15, trust_env=False
        ) as vectors,
        ollama_client(timeout=90) as ollama,
    ):
        yield VectorIndex(vectors, ollama)
