import json
from functools import lru_cache
from pathlib import Path

from shapely import intersects_xy, prepare
from shapely.geometry import shape

from ..response_cache import file_revision


COUNTRY_FILE = Path(__file__).with_name("south_america_countries.geojson")


def boundary_revision() -> tuple:
    return file_revision(COUNTRY_FILE)


@lru_cache(maxsize=1)
def boundaries(revision: tuple) -> dict:
    collection = json.loads(Path(revision[0]).read_text(encoding="utf-8"))
    result = {}
    for feature in collection["features"]:
        geometry = shape(feature["geometry"])
        prepare(geometry)
        result[feature["properties"]["country"]] = geometry
    return result


def within_country(frame, country: str, revision: tuple):
    geometry = boundaries(revision)[country]
    return frame.loc[intersects_xy(geometry, frame["longitude"], frame["latitude"])]
