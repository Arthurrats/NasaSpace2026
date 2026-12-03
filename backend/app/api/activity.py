import pandas as pd
from flask import abort, request

from ..analysis.activity import SOUTH_AMERICA, monthly_detections, summarize_activity
from ..analysis.forecast import DEFAULT_MODEL, MODELS, project_counts
from ..data.archive import archive_partitions, archive_revision
from ..data.map_index import activity_frame
from ..response_cache import cached_response
from . import api
from .filters import map_sources, requested_map_bbox


def activity_scope():
    sensors, countries = map_sources()
    west, south, east, north = requested_map_bbox(SOUTH_AMERICA, allow_wrap=False)
    scope_west, scope_south, scope_east, scope_north = SOUTH_AMERICA
    bounds = max(west, scope_west), max(south, scope_south), min(east, scope_east), min(north, scope_north)
    partitions = {(sensor, country) for sensor in sensors for country in countries}
    available_years = sorted(year for year, sources in archive_partitions().items() if partitions <= sources)
    if not available_years:
        abort(503, description="Não há um ano com arquivos para todos os sensores e países do recorte.")

    try:
        year = int(request.args.get("year", available_years[-1]))
    except ValueError:
        abort(400, description="year deve ser um ano inteiro.")
    if year not in available_years:
        abort(400, description="O ano não está disponível para todos os sensores e países do recorte.")
    return year, available_years, partitions, bounds


@api.get("/activity")
@cached_response(archive_revision)
def fire_activity() -> tuple[dict, int]:
    year, available_years, partitions, bounds = activity_scope()
    past = [previous for previous in available_years if previous < year]
    history = {previous: monthly_detections(activity_frame(previous, partitions, bounds)) for previous in past} if len(past) >= 2 else {}
    return summarize_activity(activity_frame(year, partitions, bounds), year, available_years, history), 200


@api.get("/forecast/models")
def forecast_models() -> tuple[dict, int]:
    return {"default_model": DEFAULT_MODEL, "models": {key: model.metadata for key, model in MODELS.items()}}, 200


@api.get("/forecast")
@cached_response(archive_revision)
def fire_forecast() -> tuple[dict, int]:
    model = request.args.get("model", DEFAULT_MODEL)
    if model not in MODELS:
        abort(400, description="model deve ser " + ", ".join(MODELS) + ".")
    spec = MODELS[model].metadata
    try:
        horizon = int(request.args.get("horizon", spec["default_horizon"]))
    except ValueError:
        abort(400, description="horizon deve ser um número inteiro.")
    if not 1 <= horizon <= spec["max_horizon"]:
        abort(400, description=f"horizon deve estar entre 1 e {spec['max_horizon']} para este modelo.")

    year, available_years, partitions, bounds = activity_scope()
    frame = activity_frame(year, partitions, bounds)
    if spec["frequency"] == "month":
        counts = monthly_detections(frame)
        observed = [
            {"date": f"{year}-{month:02d}-01", "detections": int(total)}
            for month, total in counts.items()
        ]
    else:
        dates = pd.date_range(f"{year}-01-01", f"{year}-12-31", tz="UTC")
        counts = frame.groupby("acq_date").size().reindex(dates, fill_value=0)
        observed = [
            {"date": day.date().isoformat(), "detections": int(total)}
            for day, total in counts.tail(28).items()
        ]
    result = project_counts(counts.tolist(), year, model, horizon)
    return {**result, "observed": observed, "available_years": available_years}, 200
