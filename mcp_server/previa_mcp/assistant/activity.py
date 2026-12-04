from collections.abc import Callable
from math import isfinite
from time import monotonic
from typing import Any


Notifier = Callable[[dict], None]

FILTER_KEYS = {
    "state",
    "region",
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
    "window",
}
NESTED_KEYS = {"primeiro", "segundo", "recorte"}


def visible_parameters(arguments: dict) -> dict:
    result: dict[str, Any] = {}
    for key, value in arguments.items():
        if key == "recortes" and isinstance(value, list):
            result[key] = [visible_parameters(scope) for scope in value if isinstance(scope, dict)]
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
        self.open_steps: dict[str, int] = {}

    def add(self, phase: str, label: str, **details) -> None:
        event = {
            "phase": phase,
            "label": label,
            "elapsed_ms": round((monotonic() - self.started) * 1000),
            **details,
        }
        event.pop("narration", None)
        stage, status = event.get("stage"), event.get("status")
        if stage and status == "running":
            step_id = len(self.events)
            self.open_steps[stage] = step_id
            event["step_id"] = step_id
        elif stage and status in {"done", "error", "skipped"} and phase != "plan_ready":
            event["step_id"] = self.open_steps.pop(stage, len(self.events))
        self.events.append(event)
        if self.notify:
            self.notify(event)

    def text(self, chunk: str) -> None:
        if self.notify:
            self.notify({"delta": chunk})


def describe_scope(filters: dict) -> str:
    area = filters.get("state") or filters.get("region") or filters.get("country")
    place = "Todo o acervo" if not area or area == "all" else f"Recorte {area}"
    dates = " a ".join(str(filters[key]) for key in ("start_date", "end_date") if filters.get(key))
    sensor = filters.get("sensor")
    turn = {"day": "Diurno", "night": "Noturno"}.get(filters.get("daynight"))
    minimum = filters.get("min_frp_mw")
    box = f"Caixa {filters['bbox']}" if filters.get("bbox") else None
    return " · ".join(
        item for item in (place, dates, sensor.upper() if sensor and sensor != "all" else None,
                          turn, f"FRP mínima {minimum} MW" if minimum is not None else None, box)
        if item
    )


def describe_result(data: dict) -> str:
    if "areas" in data:
        return " · ".join(
            f"{describe_scope(area['filters'])}: {quantity(area['total_detections'])} detecções"
            for area in data["areas"]
        )
    if "indicators" in data:
        return " · ".join(f"{row['label']}: {quantity(row['value'])}" for row in data["indicators"])
    if "predictions" in data:
        return f"{quantity(len(data['predictions']))} estimativas e {quantity(len(data.get('observed', [])))} intervalos observados."
    if "data" in data:
        count = len(data["data"])
        if data.get("period"):
            kind = "intervalos"
        else:
            kind = "registros"
        page = data.get("pagination", {})
        total = page.get("total", data.get("intervals"))
        return (
            f"{quantity(count)} {kind} recebidos de {quantity(total)}."
            if total is not None and total != count else f"{quantity(count)} {kind} recebidos."
        )
    if "total_detections" in data:
        groups = next((len(rows) for key, rows in data.items() if key.startswith("by_")), None)
        count = f"{quantity(data['total_detections'])} detecções"
        return f"{count} em {quantity(groups)} categorias." if groups is not None else f"{count} no recorte."
    for key, label in (("countries", "países"), ("models", "modelos")):
        if key in data:
            return f"{quantity(len(data[key]))} {label} disponíveis."
    if distribution := data.get("frp_distribution"):
        return f"{quantity(distribution['samples'])} medições válidas de FRP."
    return "Dados recebidos."


def quantity(value: int | float | str | None) -> str:
    if value is None:
        return "sem valor"
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return value
    return f"{value:,}".translate(str.maketrans(",.", ".,"))
