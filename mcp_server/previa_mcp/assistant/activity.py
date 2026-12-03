from collections.abc import Callable
from math import isfinite
from time import monotonic
from typing import Any

Notifier = Callable[[dict], None]

FILTER_KEYS = {
    "state",
    "country",
    "sensor",
    "start_date",
    "end_date",
    "bbox",
    "daynight",
    "min_frp_mw",
    "limit",
    "offset",
    "period",
    "group_by",
    "year",
    "model",
    "horizon",
}
NESTED_KEYS = {"primeiro", "segundo", "recorte"}


def visible_parameters(arguments: dict) -> dict:
    result: dict[str, Any] = {}
    for key, value in arguments.items():
        if key in NESTED_KEYS and isinstance(value, dict):
            result[key] = visible_parameters(
                {k: v for k, v in value.items() if k in FILTER_KEYS}
            )
        if key in FILTER_KEYS and (
            type(value) in (str, int) or (type(value) is float and isfinite(value))
        ):
            result[key] = value[:100] if isinstance(value, str) else value
    return result


class Activity:
    def __init__(self, notify: Notifier | None = None):
        self.started = monotonic()
        self.events: list[dict] = []
        self.notify = notify

    def add(self, phase: str, label: str, **details) -> None:
        event = {
            "phase": phase,
            "label": label,
            "elapsed_ms": round((monotonic() - self.started) * 1000),
            **details,
        }
        self.events.append(event)
        if self.notify:
            self.notify(event)

    def text(self, chunk: str) -> None:
        if self.notify:
            self.notify({"delta": chunk})
