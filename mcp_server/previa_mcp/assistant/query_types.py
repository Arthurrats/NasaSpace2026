from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from ..data.filters import Grouping, Limit, Offset, Period, RecordLimit, Scope, SeriesLimit


class QueryOptions(Scope):
    model_config = ConfigDict(extra="forbid")


class Detections(QueryOptions):
    operation: Literal["detections"]
    limit: RecordLimit = 5
    offset: Offset = 0


class Hotspots(QueryOptions):
    operation: Literal["hotspots"]
    limit: Limit = 5
    offset: Offset = 0


class Summary(QueryOptions):
    operation: Literal["summary"]
    group_by: Grouping | None = None


class Series(QueryOptions):
    operation: Literal["series"]
    period: Period = "month"
    limit: SeriesLimit = 12
    offset: Offset = 0


class Power(QueryOptions):
    operation: Literal["power"]


QueryOptionsUnion = Annotated[
    Detections | Hotspots | Summary | Series | Power, Field(discriminator="operation")
]


class ConversationContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parameters: QueryOptionsUnion
    has_more: bool | None = None


OPERATION_FOR_TOOL = {
    "consultar_deteccoes": ("detections", "limit", "offset"),
    "pontos_maior_frp": ("hotspots", "limit", "offset"),
    "resumir_deteccoes": ("summary", "group_by"),
    "consultar_serie": ("series", "period", "limit", "offset"),
    "consultar_frp": ("power",),
}
OPTIONS = TypeAdapter(QueryOptionsUnion)


def query_context(queries: list[dict], sources: list[dict]) -> dict | None:
    contexts = []
    for query in queries:
        args, data = query["arguments"], query["data"]
        spec = OPERATION_FOR_TOOL.get(query["tool"])
        if spec is None and ("indicators" in data or query["tool"] == "media_movel_deteccoes"):
            spec = ("summary",)
        if spec is None:
            continue
        operation, *keys = spec
        page = data.get("pagination", {})
        values = {**args.get("recorte", args), **data.get("filters", {}), **page}
        fields = {
            key: values[key]
            for key in (*Scope.model_fields, *keys)
            if values.get(key) is not None
        }
        try:
            parameters = OPTIONS.validate_python({"operation": operation, **fields})
        except ValidationError:
            continue
        contexts.append(
            ConversationContext(parameters=parameters, has_more=page.get("has_more"))
        )
    if contexts:
        specific = [
            item
            for item in contexts
            if item.parameters.country != "all"
            or item.parameters.state
            or item.parameters.region
            or item.parameters.bbox
        ]
        choices = specific or contexts
        if (
            len(
                {
                    (
                        item.parameters.country,
                        item.parameters.state,
                        item.parameters.region,
                        item.parameters.bbox,
                        item.parameters.sensor,
                    )
                    for item in choices
                }
            )
            == 1
        ):
            return choices[-1].model_dump(mode="json", exclude_none=True)
    if not queries and len(sources) == 1:
        source = sources[0]
        keys = ("country", "sensor", "start_date", "end_date")
        parameters = Summary(operation="summary", **{key: source[key] for key in keys})
        return ConversationContext(parameters=parameters).model_dump(
            mode="json", exclude_none=True
        )
    return None
