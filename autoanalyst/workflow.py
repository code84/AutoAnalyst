from collections.abc import Callable
from datetime import datetime
from typing import TypedDict

from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel

from autoanalyst.analysis import (
    Article,
    Candle,
    Label,
    ReportClaims,
    ResearchError,
    Sentiment,
    Technical,
    Ticker,
    aggregate,
    reference_claims,
    technicals,
)

Analyst = Callable[[dict], ReportClaims]
MarketFeed = Callable[[str, datetime], list[Candle]]
NewsFeed = Callable[[str, datetime], list[Article]]
Classifier = Callable[[list[str]], list[Label]]


class Request(BaseModel):
    symbol: Ticker
    as_of: datetime


class State(TypedDict, total=False):
    request: Request
    candles: list[Candle]
    articles: list[Article]
    news_status: str
    technical: Technical
    sentiment: Sentiment
    proposal: ReportClaims


class Report(BaseModel):
    symbol: Ticker
    as_of_utc: datetime
    last_candle: str
    candle_count: int
    price_source: str
    news_source: str
    news_status: str
    articles: list[Article]
    claims: ReportClaims
    interpretation: str


def research(
    request: Request,
    market: MarketFeed,
    news: NewsFeed,
    classify: Classifier,
    analyst: Analyst,
) -> State:
    @tool
    def fetch_market(symbol: Ticker) -> list[Candle]:
        """Read historical daily OHLCV for a validated US ticker."""
        return market(symbol, request.as_of)

    @tool
    def fetch_news(symbol: Ticker) -> list[Article]:
        """Read a bounded set of recent headlines for a validated US ticker."""
        return news(symbol, request.as_of)

    def retrieve_market(state: State) -> State:
        return {"candles": fetch_market.invoke({"symbol": state["request"].symbol})}

    def retrieve_news(state: State) -> State:
        try:
            articles = fetch_news.invoke({"symbol": state["request"].symbol})
        except ResearchError:
            return {"articles": [], "news_status": "provider_error"}
        return {
            "articles": articles,
            "news_status": "ready" if articles else "no_headlines",
        }

    def analyze_prices(state: State) -> State:
        return {"technical": technicals(state["candles"])}

    def analyze_news(state: State) -> State:
        if not state["articles"]:
            return {"sentiment": "unavailable"}
        try:
            labels = classify([article.headline for article in state["articles"]])
            if len(labels) != len(state["articles"]):
                raise ResearchError("The classifier returned an incomplete result.")
        except ResearchError:
            return {"sentiment": "unavailable", "news_status": "classifier_error"}
        return {"sentiment": aggregate(labels)}

    def write_report(state: State) -> State:
        return {
            "proposal": analyst(
                {
                    "symbol": state["request"].symbol,
                    "technical": {
                        key: round(value, 4)
                        for key, value in state["technical"].model_dump().items()
                    },
                    "aggregate_sentiment": state["sentiment"],
                }
            )
        }

    graph = StateGraph(State)
    for node in (
        retrieve_market,
        retrieve_news,
        analyze_prices,
        analyze_news,
        write_report,
    ):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "retrieve_market")
    graph.add_edge(START, "retrieve_news")
    graph.add_edge("retrieve_market", "analyze_prices")
    graph.add_edge("retrieve_news", "analyze_news")
    graph.add_edge(["analyze_prices", "analyze_news"], "write_report")
    graph.add_edge("write_report", END)
    with tracing_context(enabled=False):
        return graph.compile().invoke({"request": request}, {"recursion_limit": 8})


def report(state: State, *, demo: bool) -> Report:
    expected = reference_claims(state["technical"], state["sentiment"])
    proposal = state["proposal"]
    if proposal != expected:
        raise ResearchError(
            "The report failed its evidence check. No report was published."
        )
    interpretation = {
        "bullish": "Positive momentum and headline sentiment agree. Monitor for continued confirmation.",
        "bearish": "Negative momentum and headline sentiment agree. Monitor whether downside persists.",
        "watch": "The observations do not meet a directional rule. Review momentum and news as new data arrives.",
    }[proposal.stance]
    return Report(
        symbol=state["request"].symbol,
        as_of_utc=state["request"].as_of,
        last_candle=state["candles"][-1].day.isoformat(),
        candle_count=len(state["candles"]),
        price_source="synthetic fixture"
        if demo
        else "Yahoo Finance adjusted daily OHLCV via yfinance",
        news_source="synthetic fixtures" if demo else "Finnhub company news",
        news_status=state["news_status"],
        articles=state["articles"],
        claims=proposal,
        interpretation=interpretation,
    )
