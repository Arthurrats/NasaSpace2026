import re
from datetime import date

from .activity import quantity
from .query_plan import plain

COUNTRIES = {
    "brasil": "Brasil", "bolivia": "Bolívia", "colombia": "Colômbia",
    "equador": "Equador", "guiana": "Guiana", "paraguai": "Paraguai",
    "suriname": "Suriname", "uruguai": "Uruguai", "all": "Todo o acervo",
}


def display_date(value: str) -> str:
    try:
        return date.fromisoformat(value).strftime("%d/%m/%Y")
    except ValueError:
        return value


def scope_text(filters: dict) -> str:
    country = filters.get("country", "all")
    area = filters.get("state_name") or filters.get("state") or (filters["region"].replace("-", "‑").title() if filters.get("region") else None) or COUNTRIES.get(country, country)
    dates = [
        display_date(filters[key]) for key in ("start_date", "end_date")
        if filters.get(key)
    ]
    sensor = filters.get("sensor")
    turn = {"day": "diurno", "night": "noturno"}.get(filters.get("daynight"))
    minimum = filters.get("min_frp_mw")
    return " · ".join(filter(None, (
        area, " a ".join(dates), sensor.upper() if sensor and sensor != "all" else None,
        turn, f"FRP ≥ {quantity(minimum)} MW" if minimum is not None else None,
    )))


def summary_lines(data: dict, question: str) -> list[str]:
    facts = [f"Total observado: {quantity(data['total_detections'])} detecções."]
    if peak := data.get("peak_day"):
        facts.append(f"Pico: {quantity(peak['detections'])} detecções em {display_date(peak['date'])}.")
    if data.get("total_frp_mw") is not None:
        facts.append(f"FRP acumulada: {quantity(round(data['total_frp_mw'], 2))} MW.")
    groups = [(key[3:], rows) for key, rows in data.items() if key.startswith("by_") and rows]
    top = re.search(r"\btop\s*(\d{1,2})\b", question)
    limit = max(1, min(int(top[1]), 10)) if top else 5
    for key, rows in groups:
        field = "period" if key == "daynight" else key
        ranked = sorted(rows, key=lambda row: row["detections"], reverse=True)
        parts = []
        for row in ranked[:limit]:
            label = row[field]
            if key == "country":
                label = COUNTRIES.get(plain(str(label)), label)
            elif key == "daynight":
                label = {"day": "Diurno", "night": "Noturno"}.get(label, label)
            elif key == "hour":
                label = f"{label}h UTC"
            parts.append(f"{label}: {quantity(row['detections'])}")
        facts.append("Detecções por categoria: " + " · ".join(parts) + ".")
    return facts


def comparison_lines(areas: list[dict]) -> list[str]:
    facts = [
        f"{scope_text(area['filters'])}: {quantity(area['total_detections'])} detecções"
        f" e {quantity(round(area['total_frp_mw'], 2))} MW de FRP acumulada."
        for area in areas
    ]
    if len(areas) == 2:
        first, second = (area["total_detections"] for area in areas)
        change = second - first
        if first:
            facts.append(f"Variação do primeiro para o segundo recorte: {quantity(round(100 * change / first, 2))}%.")
        facts.append(f"Diferença absoluta: {quantity(abs(change))} detecções.")
    elif len(areas) > 2:
        highest = max(area["total_detections"] for area in areas)
        leaders = [scope_text(area["filters"]) for area in areas if area["total_detections"] == highest]
        facts.append("Maior contagem: " + " e ".join(leaders) + f" ({quantity(highest)} detecções).")
    return facts


def power_lines(data: dict) -> list[str]:
    distribution = data["frp_distribution"]
    samples = distribution["samples"]
    facts = [f"Medições válidas de FRP: {quantity(samples)}."]
    if samples:
        fields = (
            ("average_mw", "FRP média"), ("median_mw", "FRP mediana"),
            ("std_mw", "Desvio padrão da FRP"), ("min_mw", "FRP mínima"),
            ("p90_mw", "FRP percentil 90"), ("p99_mw", "FRP percentil 99"),
            ("max_mw", "FRP máxima"),
        )
        facts.extend(
            f"{label}: {quantity(round(distribution[key], 2))} MW."
            for key, label in fields if distribution.get(key) is not None
        )
    return facts


def series_lines(rows: list[dict], data: dict) -> list[str]:
    if not rows:
        return ["O recorte não retornou intervalos para a série."]
    peak = max(rows, key=lambda row: row["detections"])
    peak_date = display_date(peak.get("start_date") or peak.get("date") or str(peak.get("month", "")))
    moving = data.get("window")
    if moving:
        last = rows[-1]
        last_date = display_date(last["end_date"])
        return [
            f"Média móvel de {moving} intervalos: {quantity(len(rows))} valores calculados.",
            f"Último valor em {last_date}: {quantity(last['detections'])} detecções por intervalo.",
            f"Maior média da série: {quantity(peak['detections'])} em {peak_date}.",
        ]
    total = sum(row["detections"] for row in rows)
    return [
        f"{quantity(len(rows))} intervalos consultados com {quantity(total)} detecções nesses intervalos.",
        f"Maior contagem da série: {quantity(peak['detections'])} no intervalo iniciado em {peak_date}.",
    ]


def metric_lines(query: dict, question: str) -> list[str]:
    tool, data = query["tool"], query["data"]
    if areas := data.get("areas"):
        return comparison_lines(areas)
    if "predictions" in data:
        predictions = data["predictions"]
        if not predictions:
            return ["A série observada não tinha detecções suficientes para gerar uma projeção."]
        values = " · ".join(
            f"{display_date(row['date'])}: {quantity(round(row['estimate'], 2))}"
            for row in predictions
        )
        return [
            f"Projeção de {quantity(len(predictions))} intervalos pelo método {data['model']}, "
            f"com base no ano de {data['reference_year']}.",
            "Detecções estimadas por período: " + values + ".",
        ]
    if "indicators" in data:
        period = {"day": "dia", "week": "semana", "month": "mês"}.get(data["period"], "intervalo")
        return [f"{row['label']}: {quantity(row['value'])} (por {period})." for row in data["indicators"]]
    if "frp_distribution" in data:
        return power_lines(data)
    if tool == "pontos_maior_frp":
        rows = data["data"]
        if not rows:
            return ["Sem detecções com FRP registrada neste recorte."]
        facts = ["Pontos ordenados por potência radiativa do fogo (FRP em MW)."]
        facts.extend(
            f"{index}. {display_date(row['date'])} · {quantity(round(row['frp_mw'], 2))} MW "
            f"· latitude {quantity(round(row['latitude'], 4))}, longitude {quantity(round(row['longitude'], 4))}."
            for index, row in enumerate(rows, data["pagination"].get("offset", 0) + 1)
        )
        return facts
    if tool == "consultar_deteccoes":
        count = len(data["data"])
        total = data["pagination"]["total"]
        return [f"{quantity(count)} registros exibidos de {quantity(total)} detecções no recorte."]
    if tool in {"consultar_serie", "media_movel_deteccoes"}:
        return series_lines(data["data"], data)
    if tool == "consultar_setores" and data["data"]:
        rows = sorted(data["data"], key=lambda row: row["detections"], reverse=True)
        return [f"Setor {row['sector']}: {quantity(row['detections'])} detecções." for row in rows[:5]]
    if tool == "analisar_atividade" and data.get("months"):
        return [
            f"{data['year']}: {quantity(data['total_detections'])} detecções observadas.",
            *series_lines(data["months"], data)[1:],
        ]
    if "total_detections" in data:
        return summary_lines(data, question)
    return []


def answer_text(message: str, queries: list[dict], question: str) -> str:
    parts = []
    for query in queries:
        facts = metric_lines(query, question)
        if not facts:
            continue
        filters = query["data"].get("filters")
        text = " ".join(facts)
        parts.append(f"{scope_text(filters)}. {text}" if filters else text)
    return "\n\n".join(dict.fromkeys(parts)) if parts else message.strip()
