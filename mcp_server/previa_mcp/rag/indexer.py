import asyncio
import logging
from collections import Counter
from itertools import batched
from urllib.parse import urlencode
from uuid import NAMESPACE_URL, uuid4, uuid5

import httpx

from ..data.calendar import MONTHS
from ..data.client import DatasetApi, dataset_client
from .index import VectorIndex, vector_index

logger = logging.getLogger(__name__)
MONTH_NAMES = (*MONTHS[:2], "março", *MONTHS[3:])


def records(partition: dict, result: dict) -> list[dict]:
    country, sensor, year = (partition[key] for key in ("country", "sensor", "year"))
    subject = f"{country.capitalize()}, {sensor.upper()}"
    url = "/api/activity?" + urlencode(
        {"country": country, "sensor": sensor, "year": year}
    )
    frp_by_month = Counter()
    for day in result["days"]:
        frp_by_month[int(day["date"][5:7])] += day["frp_mw"]
    base = {"country": country, "sensor": sensor, "year": year, "url": url}
    documents = []
    for item in result["months"]:
        month = item["month"]
        when = f"{MONTH_NAMES[month - 1]} de {year}"
        total = item["detections"]
        text = (
            f"Em {when}, o sensor {sensor.upper()} registrou {total} detecções de focos de calor em "
            f"{country.capitalize()}, com média de {item['daily_average']:.2f} detecções por dia. "
            f"A soma aproximada da potência radiativa (FRP) foi de {frp_by_month[month]:.2f} MW."
        )
        if total:
            text += f" Data de pico das detecções {item['peak_date']}."
        if item["critical"]:
            text += " O calendário classifica este mês entre os de maior atividade diária do ano neste recorte."
        documents.append(
            {
                **base,
                "month": month,
                "title": f"{subject} · {when}",
                "start_date": item["start_date"],
                "end_date": item["end_date"],
                "text": text,
            }
        )
    total = result["total_detections"]
    peak = max(result["months"], key=lambda item: item["detections"])
    text = f"O acervo anual de {subject} em {year} contém {total} detecções de focos de calor por satélite."
    if total:
        text += f" O mês com mais detecções foi {MONTH_NAMES[peak['month'] - 1]}, com {peak['detections']}."
    documents.append(
        {
            **base,
            "month": 0,
            "title": f"{subject} · panorama de {year}",
            "start_date": result["first_date"],
            "end_date": result["last_date"],
            "text": text,
        }
    )
    return documents


async def wait_for_qdrant(index: VectorIndex) -> None:
    for attempt in range(30):
        try:
            await index.active()
            return
        except httpx.TransportError:
            if attempt == 29:
                raise
            await asyncio.sleep(1)


async def build(api: DatasetApi, index: VectorIndex) -> int:
    await wait_for_qdrant(index)
    manifest = await api.get("archive")
    prefix = await index.fingerprint(manifest["revision"])
    active = await index.active()
    if active and active.startswith(prefix):
        metrics = await index.request("GET", f"collections/{active}")
        logger.info("Índice atual com %s documentos.", metrics["points_count"])
        return metrics["points_count"]
    if not manifest["partitions"]:
        raise RuntimeError("O acervo não contém partições Parquet para indexar.")

    collection = prefix + uuid4().hex[:8]
    gate = asyncio.Semaphore(4)

    async def fetch(partition: dict) -> list[dict]:
        async with gate:
            return records(partition, await api.get("activity", **partition))

    documents = [
        item
        for group in await asyncio.gather(
            *(fetch(partition) for partition in manifest["partitions"])
        )
        for item in group
    ]
    logger.info(
        "Gerando embeddings de %s documentos com %s.", len(documents), index.model
    )
    created = False
    for batch in batched(documents, 24):
        vectors = await index.embed([document["text"] for document in batch])
        if not created:
            await index.request(
                "PUT",
                f"collections/{collection}",
                json={
                    "vectors": {"size": len(vectors[0]), "distance": "Cosine"},
                },
            )
            created = True
        points = [
            {
                "id": str(
                    uuid5(NAMESPACE_URL, document["url"] + f"#{document['month']}")
                ),
                "vector": vector,
                "payload": document,
            }
            for document, vector in zip(batch, vectors, strict=True)
        ]
        await index.request(
            "PUT",
            f"collections/{collection}/points",
            params={"wait": "true"},
            json={"points": points},
        )
        logger.info("Gravados %s documentos no lote.", len(points))

    current = await api.get("archive")
    if await index.fingerprint(current["revision"]) != prefix:
        raise RuntimeError(
            "O acervo ou modelo mudou durante a indexação. Execute novamente."
        )
    verified = await index.request(
        "POST", f"collections/{collection}/points/count", json={"exact": True}
    )
    if verified["count"] != len(documents):
        raise RuntimeError("A contagem do índice não coincide com o acervo preparado.")
    current_alias = await index.active()
    if not current_alias or not current_alias.startswith(prefix):
        await index.publish(collection, current_alias)
    logger.info("Índice pronto, com %s documentos.", len(documents))
    return len(documents)


async def main() -> None:
    async with dataset_client() as client, vector_index() as index:
        await build(DatasetApi(client), index)
