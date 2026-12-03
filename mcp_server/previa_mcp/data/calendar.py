import calendar

MONTHS = (
    "janeiro",
    "fevereiro",
    "marco",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)


def month_dates(year: int, month: str) -> dict[str, str]:
    number = MONTHS.index(month) + 1
    last = calendar.monthrange(year, number)[1]
    return {
        "start_date": f"{year}-{number:02d}-01",
        "end_date": f"{year}-{number:02d}-{last}",
    }
