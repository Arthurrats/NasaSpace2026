import json
from functools import lru_cache
from pathlib import Path

from flask import abort
from shapely import union_all
from shapely.geometry import shape

from ..response_cache import file_revision
from .territories import Territory

STATE_FILE = Path(__file__).resolve().parents[1] / "data" / "brazil_states.geojson"


def states_revision() -> tuple:
    return file_revision(STATE_FILE)


@lru_cache(maxsize=1)
def _features(revision: tuple) -> dict:
    document = json.loads(Path(revision[0]).read_text(encoding="utf-8"))
    return {feature["properties"]["code"]: feature for feature in document["features"]}


def state_catalog() -> list[dict]:
    return [feature["properties"] for feature in _features(states_revision()).values()]


@lru_cache(maxsize=27)
def _state(code: str, revision: tuple) -> tuple[dict, Territory]:
    feature = _features(revision).get(code)
    if feature is None:
        abort(400, description="Informe uma sigla de estado do Brasil, como CE.")
    return feature["properties"], Territory(shape(feature["geometry"]))


def get_state(code: str | None) -> tuple[dict, Territory] | None:
    if code is None:
        return None
    return _state(code.strip().upper(), states_revision())


REGIONS = {
    "norte": ("AC", "AM", "AP", "PA", "RO", "RR", "TO"),
    "nordeste": ("AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"),
    "centro-oeste": ("DF", "GO", "MS", "MT"),
    "sudeste": ("ES", "MG", "RJ", "SP"),
    "sul": ("PR", "RS", "SC"),
}


@lru_cache(maxsize=5)
def _region(name: str, revision: tuple) -> Territory:
    features = _features(revision)
    return Territory(union_all([shape(features[code]["geometry"]) for code in REGIONS[name]]))


def get_region(name: str | None) -> Territory | None:
    if name is None:
        return None
    if name not in REGIONS:
        abort(400, description="Região brasileira indisponível.")
    return _region(name, states_revision())
