import json
from functools import lru_cache
from pathlib import Path

from flask import abort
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
