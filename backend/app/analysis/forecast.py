from calendar import monthrange
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from functools import partial
from itertools import product
from statistics import mean, quantiles


WEEK = 7
DEFAULT_MODEL = "holt_winters"


@dataclass(frozen=True)
class ForecastStrategy:
    metadata: dict
    project: Callable[[list[int], int, int], dict]


def weekday_average(history, horizon):
    weekdays = [mean(history[index::WEEK]) for index in range(WEEK)]
    return [weekdays[index % WEEK] for index in range(horizon)]


def weekly_naive(history, horizon):
    return [history[index % WEEK] for index in range(horizon)]


def seasonal_linear(history, horizon):
    # Center within weekdays to fit one shared trend and seven weekday intercepts.
    weekday_positions = [range(day, len(history), WEEK) for day in range(WEEK)]
    time_means = [mean(positions) for positions in weekday_positions]
    count_means = [mean(history[index] for index in positions) for positions in weekday_positions]
    numerator = denominator = 0
    for positions, time_mean, count_mean in zip(weekday_positions, time_means, count_means):
        for index in positions:
            centered_time = index - time_mean
            numerator += centered_time * (history[index] - count_mean)
            denominator += centered_time ** 2
    slope = numerator / denominator
    return [
        max(0, count_means[index % WEEK] + slope * (index - time_means[index % WEEK]))
        for index in range(len(history), len(history) + horizon)
    ]


def holt_winters_fit(history, alpha, beta, gamma, damping):
    level = mean(history[:WEEK])
    trend = (mean(history[WEEK:2 * WEEK]) - level) / WEEK
    seasonal = [value - level for value in history[:WEEK]]
    squared_error = 0
    for index in range(WEEK, len(history)):
        value = history[index]
        weekday = index % WEEK
        base = level + damping * trend
        error = value - (base + seasonal[weekday])
        level = base + alpha * error
        trend = beta * (level - base) + damping * trend
        seasonal[weekday] += gamma * (value - level - seasonal[weekday])
        if index >= 2 * WEEK:
            squared_error += error ** 2
    return squared_error, level, trend, seasonal


def holt_winters(history, horizon):
    damping = .9
    # Select the smoothing coefficients by one-step error within the training window.
    candidates = (
        holt_winters_fit(history, alpha, beta, gamma, damping)
        for alpha, beta, gamma in product((.15, .4, .75), (.05, .2, .4), (.1, .3, .6))
    )
    _, level, trend, seasonal = min(candidates, key=lambda fit: fit[0])
    predictions = []
    for step in range(1, horizon + 1):
        level += damping ** step * trend
        predictions.append(max(0, level + seasonal[(len(history) + step - 1) % WEEK]))
    return predictions


def project_annual_naive(counts, year, horizon):
    return {
        "predictions": [
            {
                "date": date(year + 1, month, 1).isoformat(),
                "reference_start_date": date(year, month, 1).isoformat(),
                "reference_end_date": date(year, month, monthrange(year, month)[1]).isoformat(),
                "estimate": int(counts[month - 1]), "lower": None, "upper": None,
            }
            for month in range(1, horizon + 1)
        ],
    }


def project_daily(counts, year, horizon, *, training, predict):
    estimates = [round(value) for value in predict(counts[-training:], horizon)]
    # Refit at each origin using only earlier observations, then compare matching lead times.
    last_origin = len(counts) - horizon
    errors = [
        [actual - round(expected) for actual, expected in zip(
            counts[origin:origin + horizon], predict(counts[origin - training:origin], horizon),
        )]
        for origin in range(max(training, last_origin - 55), last_origin + 1)
    ]
    predictions = []
    for step, (estimate, residuals) in enumerate(zip(estimates, zip(*errors)), start=1):
        low, *_, high = quantiles(residuals, n=10, method="inclusive")
        predictions.append({
            "date": (date(year, 12, 31) + timedelta(days=step)).isoformat(),
            "estimate": estimate,
            "lower": max(0, estimate + min(0, round(low))),
            "upper": estimate + max(0, round(high)),
        })
    return {
        "predictions": predictions,
        "evaluation_windows": len(errors),
        "mae": round(mean(abs(error) for row in errors for error in row), 2),
    }


def daily_strategy(name, description, training, predict):
    return ForecastStrategy(
        metadata={
            "name": name, "description": description, "frequency": "day",
            "training_periods": training, "default_horizon": 14, "max_horizon": 28,
        },
        project=partial(project_daily, training=training, predict=predict),
    )


MODELS = {
    DEFAULT_MODEL: daily_strategy(
        "Holt-Winters aditivo",
        "Suavização exponencial com nível, tendência amortecida e sazonalidade semanal.",
        182, holt_winters,
    ),
    "weekday_average": daily_strategy(
        "Média por dia da semana",
        "Média das últimas quatro ocorrências do mesmo dia da semana.",
        28, weekday_average,
    ),
    "weekly_naive": daily_strategy(
        "Sazonal semanal",
        "Repete a contagem do mesmo dia da última semana observada.",
        WEEK, weekly_naive,
    ),
    "seasonal_linear": daily_strategy(
        "Regressão linear sazonal",
        "Ajusta uma tendência linear e efeitos por dia da semana aos últimos 84 dias.",
        84, seasonal_linear,
    ),
    "annual_naive": ForecastStrategy(
        metadata={
            "name": "Sazonal anual",
            "description": "Usa cada total mensal do ano selecionado como estimativa para o mesmo mês do ano seguinte.",
            "frequency": "month", "training_periods": 12, "default_horizon": 12, "max_horizon": 12,
        },
        project=project_annual_naive,
    ),
}


def project_counts(counts, year, model, horizon):
    strategy = MODELS[model]
    has_detections = any(counts)
    result = {
        "model": model, "reference_year": year, "frequency": strategy.metadata["frequency"],
        "horizon": horizon, "training_periods": strategy.metadata["training_periods"],
        "status": "ok" if has_detections else "no_detections",
        "mae": None, "evaluation_windows": 0, "predictions": [],
    }
    if has_detections:
        result.update(strategy.project(counts, year, horizon))
    return result
