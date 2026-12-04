import re
from math import isfinite

import pandas as pd
from flask import abort, request

from ..analysis.metrics import valid_frp
from ..data.archive import COUNTRIES, FILE_PREFIX, dataset_revision, filter_dates, load_file
from ..maps.brazil_states import get_region, get_state, states_revision


def requested_dates() -> tuple[pd.Timestamp | None, pd.Timestamp | None]:
    dates = []
    for parameter in ("start_date", "end_date"):
        raw = request.args.get(parameter)
        try:
            if raw and not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw):
                raise ValueError
            value = pd.to_datetime(raw, format="%Y-%m-%d", utc=True) if raw else None
        except (TypeError, ValueError):
            abort(400, description=f"{parameter} precisa estar no formato YYYY-MM-DD.")
        if value is not None and pd.isna(value):
            abort(400, description=f"{parameter} precisa estar no formato YYYY-MM-DD.")
        dates.append(value)
    start, end = dates
    if start is not None and end is not None and start > end:
        abort(400, description="start_date não pode ser posterior a end_date.")
    return start, end


def query_dataset_revision() -> tuple:
    if "state" in request.args or "region" in request.args:
        return dataset_revision(), states_revision()
    return dataset_revision()


def requested_state():
    return get_state(request.args.get("state"))


def query_frame(territory=None) -> pd.DataFrame:
    sensors, countries = map_sources()
    state = requested_state()
    region = get_region(request.args.get("region"))
    if state and region:
        abort(400, description="Escolha uma UF ou uma região brasileira por recorte.")
    if state or region:
        if "Brazil" not in countries:
            abort(400, description="O filtro geográfico exige country=brasil ou all.")
        countries = ("Brazil",)
    dates = requested_dates()
    daynight = request.args.get("daynight")
    if daynight is not None and daynight not in ("day", "night"):
        abort(400, description="daynight deve ser day ou night.")
    raw_frp = request.args.get("min_frp_mw")
    minimum_frp = None
    if raw_frp is not None:
        try:
            minimum_frp = float(raw_frp)
        except ValueError:
            abort(400, description="min_frp_mw deve ser um número finito maior ou igual a zero.")
        if not isfinite(minimum_frp) or minimum_frp < 0:
            abort(400, description="min_frp_mw deve ser um número finito maior ou igual a zero.")
    bbox = requested_map_bbox(None) if request.args.get("bbox") else None
    frames = [filter_dates(load_file(kind, name), *dates) for kind in sensors for name in countries]
    frame = pd.concat(frames, ignore_index=True)
    if bbox is not None:
        west, south, east, north = bbox
        longitude = frame["longitude"].between(west, east) if west <= east else (frame["longitude"] >= west) | (frame["longitude"] <= east)
        frame = frame.loc[longitude & frame["latitude"].between(south, north)]
    if territory is not None and not frame.empty:
        frame = frame.loc[territory.covers(frame["longitude"], frame["latitude"])]
    boundary = state[1] if state else region
    if boundary is not None and not frame.empty:
        west, south, east, north = boundary.bounds
        frame = frame.loc[frame["longitude"].between(west, east) & frame["latitude"].between(south, north)]
        frame = frame.loc[boundary.covers(frame["longitude"], frame["latitude"])]
    if daynight is not None:
        frame = frame.loc[frame["daynight"].astype("string").str.strip().str.upper() == daynight[0].upper()]
    if minimum_frp is not None:
        frame = frame.loc[valid_frp(frame["frp"]).ge(minimum_frp)]
    return frame


def map_sources() -> tuple:
    sensor = request.args.get("sensor", "all").strip().lower()
    if sensor not in {"all", *FILE_PREFIX}:
        abort(400, description="sensor deve ser all, modis ou viirs.")
    country = request.args.get("country", "all").strip().lower()
    countries = tuple(name for name, slug in COUNTRIES.items() if country in {"all", slug, name.lower()})
    if not countries:
        abort(400, description="País indisponível.")
    return tuple(FILE_PREFIX) if sensor == "all" else (sensor,), countries


def requested_map_bbox(default=(-180, -90, 180, 90), *, allow_wrap=True, parameter="bbox"):
    raw = request.args.get(parameter)
    if raw is None:
        return default
    try:
        west, south, east, north = map(float, raw.split(","))
    except ValueError:
        abort(400, description="bbox deve usar oeste,sul,leste,norte.")
    if not (-180 <= west <= 180 and -180 <= east <= 180 and -90 <= south < north <= 90):
        abort(400, description="bbox contém coordenadas inválidas.")
    east_unwrapped = east + 360 if allow_wrap and west > east else east
    if east_unwrapped <= west:
        abort(400, description="bbox precisa ter largura positiva.")
    return west, south, east, north
