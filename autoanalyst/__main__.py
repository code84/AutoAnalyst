import argparse
import json
import logging
import os
from datetime import UTC, datetime
from functools import partial

from pydantic import ValidationError

from autoanalyst.analysis import ResearchError
from autoanalyst.benchmark import benchmark
from autoanalyst.fixtures import (
    AS_OF,
    HEADLINES,
    candles_for,
    fixture_analyst,
    fixture_classifier,
    headlines_for,
)
from autoanalyst.llm import DEFAULT_MODEL, GEMINI_MODEL, GeminiAnalyst, OpenAIAnalyst
from autoanalyst.providers import company_news, finbert, prices
from autoanalyst.workflow import Request, report, research


def secret(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ResearchError(f"Set {name} in your process environment.")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description="AutoAnalyst financial research")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "demo", help="Run the graph with offline fixtures"
    ).add_argument("ticker", nargs="?", default="RISE", choices=sorted(HEADLINES))
    research_parser = commands.add_parser(
        "research", help="Research a US stock using live providers"
    )
    research_parser.add_argument("ticker")
    benchmark_parser = commands.add_parser(
        "benchmark", help="Compare the graph with one LLM call per case"
    )
    benchmark_parser.add_argument("--runs", type=int, default=1, choices=range(1, 6))
    for live_parser in (research_parser, benchmark_parser):
        live_parser.add_argument(
            "--provider", choices=("openai", "gemini"), default="openai"
        )
    args = parser.parse_args()
    for logger in ("httpx", "httpcore", "openai", "yfinance"):
        logging.getLogger(logger).setLevel(logging.CRITICAL)
    try:
        if args.command == "demo":
            state = research(
                Request(symbol=args.ticker, as_of=AS_OF),
                candles_for,
                headlines_for,
                fixture_classifier,
                fixture_analyst,
            )
            print(report(state, demo=True).model_dump_json(indent=2, ensure_ascii=True))
            return 0
        request = None
        if args.command == "research":
            request = Request(
                symbol=args.ticker.strip().upper(), as_of=datetime.now(UTC)
            )
            news = partial(company_news, key=secret("FINNHUB_API_KEY"))
        if args.provider == "gemini":
            model = GEMINI_MODEL
            analyst = GeminiAnalyst(secret("GEMINI_API_KEY"))
        else:
            model = os.environ.get("OPENAI_MODEL", DEFAULT_MODEL)
            analyst = OpenAIAnalyst(secret("OPENAI_API_KEY"), model)
        try:
            if request is not None:
                state = research(request, prices, news, finbert, analyst)
                print(
                    report(state, demo=False).model_dump_json(
                        indent=2, ensure_ascii=True
                    )
                )
            else:
                print(
                    json.dumps(benchmark(analyst, finbert, args.runs, model), indent=2)
                )
        finally:
            analyst.close()
    except ValidationError:
        parser.exit(2, "Error: enter a US stock symbol such as AAPL or BRK.B.\n")
    except ModuleNotFoundError:
        parser.exit(
            2,
            "Error: install the live dependencies with uv sync --locked --extra live.\n",
        )
    except ResearchError as exc:
        parser.exit(1, f"Error: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
