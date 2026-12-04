from collections import Counter
from collections.abc import Iterable
from datetime import date
from functools import wraps
from math import isfinite

Chart = dict
GROUPS = {
    "by_country": ("country", "Detecções por país"),
    "by_hour": ("hour", "Detecções por hora UTC"),
    "by_sensor": ("sensor", "Detecções por sensor"),
    "by_satellite": ("satellite", "Detecções por satélite"),
    "by_intensity": ("intensity", "Detecções por nível de confiança"),
    "by_daynight": ("period", "Detecções por turno"),
    "by_frp_band": ("band", "Detecções por faixa de FRP"),
}
DAY_NIGHT = {"day": "Diurno", "night": "Noturno", "unknown": "Desconhecido"}
INTENSITY = {"low": "Baixa", "medium": "Média", "high": "Alta"}
FRP_BANDS = ["Abaixo de 10 MW", "10 a <50 MW", "50 a <100 MW", "100 a <500 MW", "500 MW ou mais"]


def chart(
    title: str, metric: str, unit: str, values: Iterable[tuple[str, int | float | None]],
    *, kind: str = "bars",
) -> Chart:
    return {
        "type": kind,
        "title": title,
        "metric": metric,
        "unit": unit,
        "points": [
            {"label": str(label), "value": value}
            for label, value in values
            if type(value) in (int, float) and isfinite(value)
        ],
    }


def scope_label(filters: dict, index: int) -> str:
    area = filters.get("state_name") or filters.get("state") or filters.get("region") or filters.get("country")
    dates = " a ".join(filters[key] for key in ("start_date", "end_date") if filters.get(key))
    sensor = filters.get("sensor")
    turn = DAY_NIGHT.get(filters.get("daynight"))
    minimum = filters.get("min_frp_mw")
    return " · ".join(filter(None, (
        area.title() if area and area != "all" else None,
        dates, sensor.upper() if sensor and sensor != "all" else None, turn,
        f"FRP ≥ {minimum} MW" if minimum is not None else None,
    ))) or f"Recorte {index}"


def group_label(key: str, value) -> str:
    if key == "period":
        return DAY_NIGHT.get(value, str(value))
    if key == "intensity":
        return INTENSITY.get(value, str(value))
    if key == "hour":
        return f"{value}h UTC"
    if key == "band" and isinstance(value, int) and 0 <= value < len(FRP_BANDS):
        return FRP_BANDS[value]
    return str(value)


def group_charts(data: dict) -> list[Chart]:
    charts = []
    for key, (field, title) in GROUPS.items():
        if data.get(key):
            charts.append(chart(title, "detections", "detecções", (
                (group_label(field, row[field]), row["detections"]) for row in data[key]
            )))
    return charts


def forecast_chart(data: dict) -> Chart:
    observed = [(row["date"], row["detections"]) for row in data.get("observed", [])]
    predicted = [(row["date"], row["estimate"]) for row in data["predictions"]]
    result = chart("Detecções observadas e estimadas", "detections", "detecções", observed + predicted, kind="trend")
    if predicted:
        result["projected_from"] = len(observed)
    return result


def tool_charts(name: str, data: dict) -> list[Chart]:
    if name in {"validar_solicitacao", "filtrar_deteccoes"}:
        filters = data.get("filters", {})
        if start := filters.get("start_date"):
            if end := filters.get("end_date"):
                days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
                return [chart("Duração do recorte", "days", "dias", [(f"{start} a {end}", days)])]
        return []
    if spec := data.get("chart"):
        title = "Evolução por intervalo" if spec["type"] == "trend" else "Valores por categoria"
        return [{"title": title, **spec}]
    if "predictions" in data:
        return [forecast_chart(data)]
    if "areas" in data:
        return [
            chart(title, field, unit, (
                (scope_label(area["filters"], index), area.get(field))
                for index, area in enumerate(data["areas"], 1)
            ))
            for title, field, unit in (
                ("Detecções por recorte", "total_detections", "detecções"),
                ("FRP acumulada por recorte", "total_frp_mw", "MW"),
            )
        ]
    if "indicators" in data:
        indicators = data["indicators"]
        period = {"day": "dia", "week": "semana", "month": "mês"}.get(data.get("period"), "intervalo")
        return [
            chart(
                row["label"],
                "active_intervals" if row["label"] == "Intervalos com detecções" else "detections",
                "intervalos" if row["label"] == "Intervalos com detecções" else f"detecções por {period}",
                [(row["label"], row["value"])],
            )
            for row in indicators
        ]
    if name == "pontos_maior_frp":
        offset = data["pagination"]["offset"]
        return [chart("FRP dos pontos ranqueados", "frp_mw", "MW", (
            (f"#{index} · {row['date']}", row.get("frp_mw"))
            for index, row in enumerate(data["data"], offset + 1)
        ))]
    if name in {"consultar_deteccoes", "requisitar_deteccoes"}:
        counts = Counter(row["date"] for row in data["data"] if row.get("date"))
        return [chart("Registros desta página por data", "detections", "detecções", sorted(counts.items()), kind="trend")]
    if name == "consultar_setores":
        return [chart("Detecções por setor", "detections", "detecções", (
            (f"Setor {row['sector']}", row["detections"]) for row in data["data"]
        ))]
    if name in {"consultar_serie", "media_movel_deteccoes", "analisar_atividade"}:
        title = "Média móvel de detecções" if name == "media_movel_deteccoes" else "Evolução das detecções"
        rows = data.get("months", data.get("data", []))
        return [chart(title, "detections", "detecções", (
            (row.get("start_date") or row.get("date") or row.get("month"), row["detections"])
            for row in rows
        ), kind="trend")]
    if distribution := data.get("frp_distribution"):
        return [
            *group_charts(data),
            chart("Indicadores de potência radiativa", "frp_mw", "MW", (
                (label, distribution.get(field)) for label, field in (
                    ("Média", "average_mw"), ("Mediana", "median_mw"),
                    ("Percentil 90", "p90_mw"), ("Percentil 99", "p99_mw"), ("Máxima", "max_mw"),
                )
            )),
        ]
    if grouped := group_charts(data):
        return grouped
    if "total_detections" in data:
        return [chart("Total no recorte", "detections", "detecções", [("Detecções observadas", data["total_detections"])])]
    if "matches" in data:
        counts = Counter(row.get("country") for row in data["matches"] if row.get("country"))
        return [chart("Trechos recuperados por país", "matches", "trechos", counts.most_common())]
    for field, title, unit in (("countries", "Países no catálogo", "países"), ("states", "UFs no catálogo", "UFs")):
        if field in data:
            return [chart(title, field, unit, [(title, len(data[field]))])]
    if "models" in data:
        return [
            chart(title, "default_horizon", unit, (
                (entry.get("name", model), entry.get("default_horizon"))
                for model, entry in data["models"].items() if entry.get("frequency") == frequency
            ))
            for frequency, title, unit in (
                ("day", "Horizonte padrão dos modelos diários", "dias"),
                ("month", "Horizonte padrão dos modelos mensais", "meses"),
            )
        ]
    return []


def with_charts(tool):
    @wraps(tool)
    async def run(*args, **kwargs):
        data = await tool(*args, **kwargs)
        charts = data["charts"] if "charts" in data else tool_charts(tool.__name__, data)
        return {**data, "charts": [spec for spec in charts if spec["points"]]}

    return run
