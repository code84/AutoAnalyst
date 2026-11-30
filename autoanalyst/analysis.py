import math
from datetime import date, datetime
from itertools import pairwise
from statistics import fmean
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

Ticker = Annotated[str, StringConstraints(pattern=r"^[A-Z]{1,5}([.-][A-Z])?$")]
Label = Literal["positive", "neutral", "negative"]
Sentiment = Literal["positive", "neutral", "negative", "unavailable"]
Stance = Literal["bullish", "bearish", "watch"]


class ResearchError(Exception):
    """A concise error suitable for the CLI."""


class Candle(BaseModel):
    day: date
    open: float
    high: float
    low: float
    close: float
    volume: int


class Article(BaseModel):
    headline: str
    published_at: datetime
    source: str


class Technical(BaseModel):
    close: float
    rsi: float
    macd: float
    signal: float
    histogram: float


class ReportClaims(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    close: float
    rsi: float
    macd: float
    signal: float
    histogram: float
    sentiment: Sentiment
    stance: Stance
    evidence: list[Literal["market", "news"]]


def ema(values: list[float], span: int) -> list[float]:
    alpha = 2 / (span + 1)
    result = [fmean(values[:span])]
    for value in values[span:]:
        result.append(result[-1] + alpha * (value - result[-1]))
    return result


def technicals(candles: list[Candle]) -> Technical:
    if len(candles) < 34:
        raise ResearchError("At least 34 valid daily candles are required.")
    days = [candle.day for candle in candles]
    if days != sorted(set(days)):
        raise ResearchError("Daily candles must be sorted and unique.")
    for candle in candles:
        prices = (candle.open, candle.high, candle.low, candle.close)
        if (
            not all(math.isfinite(value) and value > 0 for value in prices)
            or candle.low > min(candle.open, candle.close)
            or candle.high < max(candle.open, candle.close)
            or candle.volume < 0
        ):
            raise ResearchError("Market data contains an invalid candle.")

    closes = [candle.close for candle in candles]
    changes = [current - previous for previous, current in pairwise(closes)]
    gains = [max(change, 0.0) for change in changes]
    losses = [max(-change, 0.0) for change in changes]
    gain, loss = fmean(gains[:14]), fmean(losses[:14])
    for next_gain, next_loss in zip(gains[14:], losses[14:]):
        gain = (13 * gain + next_gain) / 14
        loss = (13 * loss + next_loss) / 14
    rsi = 100 * gain / (gain + loss) if gain + loss else 50.0

    fast, slow = ema(closes, 12), ema(closes, 26)
    line = [short - long for short, long in zip(fast[14:], slow)]
    signal = ema(line, 9)[-1]
    return Technical(
        close=closes[-1],
        rsi=rsi,
        macd=line[-1],
        signal=signal,
        histogram=line[-1] - signal,
    )


def aggregate(labels: list[Label]) -> Sentiment:
    if not labels:
        return "unavailable"
    balance = labels.count("positive") - labels.count("negative")
    if balance > 0:
        return "positive"
    if balance < 0:
        return "negative"
    return "neutral"


def reference_claims(technical: Technical, sentiment: Sentiment) -> ReportClaims:
    stance: Stance = "watch"
    histogram = round(technical.histogram, 4)
    rsi = round(technical.rsi, 4)
    if histogram > 0 and 50 <= rsi < 70 and sentiment == "positive":
        stance = "bullish"
    elif histogram < 0 and 30 < rsi < 50 and sentiment == "negative":
        stance = "bearish"
    return ReportClaims(
        **{key: round(value, 4) for key, value in technical.model_dump().items()},
        sentiment=sentiment,
        stance=stance,
        evidence=["market"] if sentiment == "unavailable" else ["market", "news"],
    )
