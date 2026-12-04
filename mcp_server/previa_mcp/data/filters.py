from datetime import date
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, model_validator

Sensor = Literal["all", "modis", "viirs"]
State = Annotated[
    str, Field(pattern=r"^[A-Z]{2}$", description="Sigla da UF brasileira, como CE.")
]
Country = Annotated[
    str, Field(min_length=1, max_length=40, description="ID de listar_paises ou all.")
]
Bbox = Annotated[
    str, Field(max_length=100, description="Oeste,sul,leste,norte em graus.")
]
StartDate = Annotated[
    date | None, Field(description="Primeira data inclusiva em YYYY-MM-DD.")
]
EndDate = Annotated[
    date | None, Field(description="Última data inclusiva em YYYY-MM-DD.")
]
Region = Literal["norte", "nordeste", "centro-oeste", "sudeste", "sul"]
DayNight = Literal["day", "night"]
MinimumFRP = Annotated[
    float,
    Field(ge=0, allow_inf_nan=False, description="Potência radiativa mínima em MW."),
]
Limit = Annotated[int, Field(ge=1, le=25)]
RecordLimit = Annotated[int, Field(ge=1, le=200)]
SeriesLimit = Annotated[int, Field(ge=1, le=366)]
Offset = Annotated[int, Field(ge=0, le=1_000_000_000)]
Grouping = Literal["country", "sensor", "satellite", "intensity", "daynight", "hour"]
Period = Literal["day", "week", "month"]


class Scope(BaseModel):
    country: Country = "all"
    state: State | None = None
    region: Region | None = None
    sensor: Sensor = "all"
    start_date: StartDate = None
    end_date: EndDate = None
    bbox: Bbox | None = None
    daynight: DayNight | None = None
    min_frp_mw: MinimumFRP | None = None

    @model_validator(mode="after")
    def ordered_dates(self) -> Self:
        if self.state and self.region:
            raise ValueError("Escolha uma UF ou uma região brasileira por recorte.")
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("A data inicial precisa vir antes da data final.")
        return self
