from collections import defaultdict
from math import isclose
from statistics import fmean
from time import perf_counter

from autoanalyst.analysis import ReportClaims, ResearchError
from autoanalyst.fixtures import AS_OF, HEADLINES, candles_for, headlines_for
from autoanalyst.workflow import Analyst, Classifier, Request, research

# Hand-labeled headline sentiment and independently calculated numerical references.
REFERENCES = {
    "RISE": (
        102.0,
        53.0459,
        0.4150,
        0.2617,
        0.1533,
        "positive",
        "bullish",
        ["market", "news"],
    ),
    "FALL": (
        98.0,
        46.9541,
        -0.4150,
        -0.2617,
        -0.1533,
        "negative",
        "bearish",
        ["market", "news"],
    ),
    "FLAT": (100.0, 50.0, 0.0, 0.0, 0.0, "neutral", "watch", ["market", "news"]),
    "QUIET": (100.0, 50.0, 0.0, 0.0, 0.0, "unavailable", "watch", ["market"]),
}
FIELDS = (
    "close",
    "rsi",
    "macd",
    "signal",
    "histogram",
    "sentiment",
    "stance",
    "evidence",
)


def score(answer: ReportClaims | None, symbol: str) -> dict:
    if answer is None:
        return {
            "parsed": False,
            "success": False,
            "correct_fields": 0,
            "incorrect_fields": None,
            "failed_fields": list(FIELDS),
        }
    values = answer.model_dump()
    errors = []
    for field, expected in zip(FIELDS, REFERENCES[symbol], strict=True):
        actual = values[field]
        if isinstance(expected, float):
            matches = isclose(actual, expected, rel_tol=0, abs_tol=0.000100001)
        else:
            matches = actual == expected
        if not matches:
            errors.append(field)
    return {
        "parsed": True,
        "success": not errors,
        "correct_fields": len(FIELDS) - len(errors),
        "incorrect_fields": len(errors),
        "failed_fields": errors,
    }


def benchmark(analyst: Analyst, classify: Classifier, runs: int, model: str) -> dict:
    rows = []
    grouped = defaultdict(list)
    for run in range(1, runs + 1):
        for case_index, symbol in enumerate(HEADLINES):
            request = Request(symbol=symbol, as_of=AS_OF)
            raw = {
                "symbol": symbol,
                "candles": [
                    [c.day.isoformat(), c.open, c.high, c.low, c.close, c.volume]
                    for c in candles_for(symbol, AS_OF)
                ],
                "headlines": [
                    article.headline for article in headlines_for(symbol, AS_OF)
                ],
            }
            arms = ("langgraph", "single_llm")
            for arm in arms if (run + case_index) % 2 else reversed(arms):
                started = perf_counter()
                error = None
                try:
                    if arm == "langgraph":
                        state = research(
                            request, candles_for, headlines_for, classify, analyst
                        )
                        answer = state["proposal"]
                        error = (
                            state["news_status"]
                            if state["news_status"] == "classifier_error"
                            else None
                        )
                    else:
                        answer = analyst(raw)
                except ResearchError as exc:
                    answer, error = None, str(exc)
                result = score(answer, symbol)
                row = {
                    "run": run,
                    "symbol": symbol,
                    "arm": arm,
                    **result,
                    "latency_seconds": round(perf_counter() - started, 3),
                    "error": error,
                }
                grouped[arm].append(row)
                rows.append(row)

    summary = {}
    for arm, trials in grouped.items():
        parsed = [trial for trial in trials if trial["parsed"]]
        summary[arm] = {
            "trials": len(trials),
            "task_success_rate": fmean(trial["success"] for trial in trials),
            "field_accuracy": fmean(
                trial["correct_fields"] / len(FIELDS) for trial in trials
            ),
            "unsupported_fields_per_parsed_report": (
                fmean(trial["incorrect_fields"] for trial in parsed) if parsed else None
            ),
            "parse_rate": len(parsed) / len(trials),
            "mean_latency_seconds": round(
                fmean(trial["latency_seconds"] for trial in trials), 3
            ),
        }
    return {
        "dataset": "four synthetic daily-candle and headline cases",
        "model": model,
        "repeats_per_case": runs,
        "summary": summary,
        "trials": rows,
    }
