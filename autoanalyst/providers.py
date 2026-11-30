import json
import unicodedata
from datetime import datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from autoanalyst.analysis import Article, Candle, Label, ResearchError

FINBERT_REPO = "ProsusAI/finbert"
FINBERT_REVISION = "0bc2ac10dda6929bcb1f77ccc43c7ec5c424f031"
NEWS_CAP = 12
NEWS_WINDOW = timedelta(days=7)
PRICE_WINDOW = 120


def prices(symbol: str, now: datetime) -> list[Candle]:
    import yfinance as yf

    cutoff = now.astimezone(ZoneInfo("America/New_York")).date()
    try:
        table = yf.Ticker(symbol.replace(".", "-")).history(
            period="1y", interval="1d", auto_adjust=True, timeout=12
        )
        records = [
            Candle(
                day=row.Index.date(),
                open=row.Open,
                high=row.High,
                low=row.Low,
                close=row.Close,
                volume=row.Volume,
            )
            for row in table.itertuples()
            if row.Index.date() < cutoff
        ]
    except (
        OSError,
        RuntimeError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
    ) as exc:
        raise ResearchError(
            "Yahoo Finance did not return usable daily prices."
        ) from exc
    if not records or (cutoff - records[-1].day).days > 7:
        raise ResearchError(
            "Daily prices are missing or more than seven calendar days old."
        )
    return records[-PRICE_WINDOW:]


def clean_text(value: str, limit: int) -> str:
    return " ".join(
        "".join(
            char
            for char in value[: limit * 2]
            if not unicodedata.category(char).startswith("C")
        ).split()
    )[:limit]


def company_news(symbol: str, now: datetime, key: str) -> list[Article]:
    import httpx

    start = now - NEWS_WINDOW
    headers = {"X-Finnhub-Token": key}
    params = {
        "symbol": symbol.replace("-", "."),
        "from": start.date().isoformat(),
        "to": now.date().isoformat(),
    }
    try:
        with (
            httpx.Client(timeout=10, follow_redirects=False, trust_env=False) as client,
            client.stream(
                "GET",
                "https://finnhub.io/api/v1/company-news",
                headers=headers,
                params=params,
            ) as response,
        ):
            response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes(chunk_size=16_384):
                body.extend(chunk)
                if len(body) > 2_000_000:
                    raise ResearchError("Finnhub news exceeded the response limit.")
        records = json.loads(body)
    except (httpx.HTTPError, ValueError) as exc:
        raise ResearchError("Finnhub news request failed.") from exc
    if not isinstance(records, list):
        raise ResearchError("Finnhub returned an unexpected news response.")

    candidates = []
    for item in records:
        if not isinstance(item, dict):
            continue
        timestamp, headline, source = (
            item.get(field) for field in ("datetime", "headline", "source")
        )
        if (
            type(timestamp) is not int
            or not start.timestamp() <= timestamp <= now.timestamp()
        ):
            continue
        if not isinstance(headline, str) or not isinstance(source, str):
            continue
        title = clean_text(headline, 300)
        if title:
            candidates.append(
                Article(
                    headline=title,
                    source=clean_text(source, 80) or "Unspecified",
                    published_at=datetime.fromtimestamp(timestamp, now.tzinfo),
                )
            )

    articles = {}
    for article in sorted(candidates, key=lambda item: item.published_at, reverse=True):
        articles.setdefault(article.headline.casefold(), article)
        if len(articles) == NEWS_CAP:
            break
    return list(articles.values())


@lru_cache(maxsize=1)
def _load_finbert():
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    options = {"revision": FINBERT_REVISION, "trust_remote_code": False, "token": False}
    tokenizer = AutoTokenizer.from_pretrained(FINBERT_REPO, **options)
    model = AutoModelForSequenceClassification.from_pretrained(
        FINBERT_REPO, use_safetensors=True, **options
    ).eval()
    return tokenizer, model


def finbert(headlines: list[str]) -> list[Label]:
    import torch

    try:
        tokenizer, model = _load_finbert()
        tokens = tokenizer(
            headlines,
            truncation=True,
            max_length=128,
            padding=True,
            return_tensors="pt",
        )
        with torch.inference_mode():
            ids = model(**tokens).logits.argmax(dim=-1).tolist()
        labels = [model.config.id2label[index].lower() for index in ids]
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        raise ResearchError("FinBERT could not load or score the headlines.") from exc
    if any(label not in {"positive", "negative", "neutral"} for label in labels):
        raise ResearchError("FinBERT returned an unexpected label.")
    return labels
