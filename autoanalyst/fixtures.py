from datetime import UTC, date, datetime, timedelta

from autoanalyst.analysis import (
    Article,
    Candle,
    Label,
    ReportClaims,
    Technical,
    reference_claims,
)

AS_OF = datetime(2025, 2, 1, 12, tzinfo=UTC)
HEADLINES: dict[str, tuple[str, Label] | None] = {
    "RISE": (
        "RISE beats profit estimates and raises its full-year earnings forecast.",
        "positive",
    ),
    "FALL": (
        "FALL reports widening losses and cuts its full-year revenue forecast.",
        "negative",
    ),
    "FLAT": (
        "FLAT announces the date of its scheduled annual shareholder meeting.",
        "neutral",
    ),
    "QUIET": None,
}


def candles_for(symbol: str, _: datetime) -> list[Candle]:
    direction = {"RISE": 1, "FALL": -1, "FLAT": 0, "QUIET": 0}[symbol]
    days = [date(2025, 1, 31) - timedelta(days=i) for i in range(110)]
    days = sorted(day for day in days if day.weekday() < 5)[-60:]
    close = 100.0
    candles = []
    for index, day in enumerate(days):
        step = (1.2, -0.9, 0.7, -1.0)[index % 4] + (0.2 if index >= 50 else 0)
        previous = close
        close = round(previous + direction * step, 2)
        candles.append(
            Candle(
                day=day,
                open=previous,
                high=max(previous, close) + 0.5,
                low=min(previous, close) - 0.5,
                close=close,
                volume=100_000 + index,
            )
        )
    return candles


def headlines_for(symbol: str, _: datetime) -> list[Article]:
    item = HEADLINES[symbol]
    if item is None:
        return []
    return [
        Article(
            headline=item[0], published_at=AS_OF - timedelta(days=1), source="Synthetic"
        )
    ]


def fixture_classifier(headlines: list[str]) -> list[Label]:
    labels = dict(item for item in HEADLINES.values() if item is not None)
    return [labels[title] for title in headlines]


def fixture_analyst(evidence: dict) -> ReportClaims:
    return reference_claims(
        Technical.model_validate(evidence["technical"]), evidence["aggregate_sentiment"]
    )
