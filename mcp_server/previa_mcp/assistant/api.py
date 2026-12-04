import asyncio
import json
import logging
from contextlib import suppress
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse

from .activity import Notifier
from .pipeline import run_chat
from .query_types import ConversationContext
from .validation import MAX_MESSAGE_LENGTH, MAX_MESSAGES

MAX_BODY = 36 * 1024
NDJSON = "application/x-ndjson"
logger = logging.getLogger(__name__)


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_MESSAGE_LENGTH),
    ]


class Prompt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[Message] = Field(min_length=1, max_length=MAX_MESSAGES)
    think: bool = Field(default=False, strict=True)
    mode: Literal["auto", "chat"] = "auto"
    context: ConversationContext | None = None


def response(payload: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(
        payload, status_code=status, headers={"Cache-Control": "no-store"}
    )


def failure(status: int, message: str) -> JSONResponse:
    return response({"error": {"message": message}}, status)


async def execute(prompt: Prompt, notify: Notifier | None = None) -> tuple[int, dict]:
    try:
        async with asyncio.timeout(105):
            result = await run_chat(
                [message.model_dump() for message in prompt.messages],
                think=prompt.think,
                context=prompt.context,
                notify=notify,
                mode=prompt.mode,
            )
            return 200, result
    except TimeoutError:
        return 504, {
            "error": {"message": "A consulta demorou demais. Tente um recorte menor."}
        }
    except Exception:
        logger.warning("Falha na consulta ao MCP ou ao Ollama.", exc_info=True)
        return 503, {
            "error": {
                "message": "O assistente local está indisponível. Verifique os serviços MCP e Ollama."
            }
        }


async def event_stream(prompt: Prompt):
    queue: asyncio.Queue = asyncio.Queue()

    def notify(event: dict) -> None:
        if "delta" in event:
            queue.put_nowait({"type": "delta", "text": event["delta"]})
        else:
            queue.put_nowait({"type": "activity", "event": event})

    async def produce():
        status, result = await execute(prompt, notify)
        queue.put_nowait(
            {"type": "result", "result": result}
            if status == 200
            else {"type": "error", **result}
        )

    task = asyncio.create_task(produce())
    try:
        while True:
            item = await queue.get()
            yield json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n"
            if item["type"] in {"result", "error"}:
                break
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


async def assistant(request: Request) -> JSONResponse | StreamingResponse:
    if request.headers.get("sec-fetch-site") == "cross-site":
        return failure(403, "Origem da requisição não permitida.")
    if (
        request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        != "application/json"
    ):
        return failure(415, "Envie a conversa em JSON.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY:
            return failure(413, "A conversa excede o limite da requisição.")
        body.extend(chunk)
    try:
        prompt = Prompt.model_validate(json.loads(body))
        if prompt.messages[-1].role != "user":
            raise ValueError
    except (ValueError, UnicodeError):
        return failure(400, "Confira a conversa e os parâmetros enviados.")
    if any(
        accept.split(";", 1)[0].strip() == NDJSON
        for accept in request.headers.get("accept", "").split(",")
    ):
        return StreamingResponse(
            event_stream(prompt),
            media_type=NDJSON,
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )
    status, payload = await execute(prompt)
    return response(payload, status)
