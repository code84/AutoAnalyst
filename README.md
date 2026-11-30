# AutoAnalyst

AutoAnalyst is a local, read-only financial research CLI for US stock symbols. It gathers daily prices and recent headlines, computes RSI and MACD, scores sentiment with FinBERT, and verifies a structured report before publishing it.

```text
             prices tool -> technical analyst -+
validated                                     +-> report writer -> evidence check -> JSON
ticker       news tool   -> sentiment analyst -+
```

LangGraph schedules the fixed workflow. The retrieval tools receive the validated ticker from the application. The report model receives rounded indicators and aggregate sentiment. Its response uses a Pydantic schema, and the application checks each claim before rendering the final report. This is a multi-agent workflow with specialized roles and one generative model call per report.

## Run

Launch the browser dashboard in the existing Windows environment:

```powershell
.\.venv\Scripts\python.exe -m autoanalyst.dashboard
```

Open [localhost:8765](http://127.0.0.1:8765). Select **RISE**, **FALL**, **FLAT**, or **QUIET** to compare reports. Use the date ranges, hover over the chart or navigate with arrow keys, and open **Technicals**, **News & sentiment**, or **Methodology**. **Export report** downloads a readable text file. All sample views run without keys.

For a reviewer, share `output/AutoAnalyst-Offline-Demo.zip`. Extract it and open `index.html` in a browser. The six files also work from a static host. Regenerate `samples.js` with `python -m autoanalyst.dashboard --build-samples` after changing fixtures or report fields.

### Live browser research with Gemini

Install the live dependencies. Set `FINNHUB_API_KEY` and `GEMINI_API_KEY` in the server process, then launch the dashboard and choose **Live ticker**. If you keep the rotated keys in the ignored project-local `.env`, load it through uv:

```powershell
uv sync --locked --extra live
uv run --locked --extra live --env-file .env python -m autoanalyst.dashboard
uv run --locked --extra live --env-file .env python -m autoanalyst benchmark --provider gemini --runs 1
```

Gemini uses `gemini-3.1-flash-lite`, which Google lists on its [free tier](https://ai.google.dev/gemini-api/docs/pricing). Keep the Google project on its free tier if you want to avoid charges. Availability and quotas depend on your account. The dashboard binds to loopback, requires same-origin live requests, and keeps both API keys on the server. The static demo contains only synthetic samples and makes no live provider calls.

### Terminal workflow

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and use Python 3.13. From the repository root:

```powershell
uv sync --locked
uv run --locked python -m autoanalyst demo RISE
uv run --locked python -m autoanalyst demo QUIET
uv run --locked pytest -q
```

The demo uses synthetic prices and headlines, a deterministic classifier, and a local report writer. It requires no credentials after installation.

For live research, install the live extra and supply `FINNHUB_API_KEY` and `OPENAI_API_KEY` in your process environment through your usual secret manager. `OPENAI_MODEL` optionally overrides the default snapshot `gpt-5-mini-2025-08-07`. Use a model that supports Responses API structured output.

```powershell
uv sync --locked --extra live
uv run --locked --extra live python -m autoanalyst research AAPL
```

The first real sentiment run downloads the pinned FinBERT weights (approximately 438 MB). Windows and Linux use the official CPU wheel index for PyTorch. A valid research request fetches prices and news concurrently. A price failure stops the report. A news failure produces an explicit unavailable status and a watch stance. An unsupported model answer stops publication.

## Benchmark

```powershell
uv run --locked --extra live python -m autoanalyst benchmark --runs 3 > benchmark-results.json
```

This command uses `OPENAI_API_KEY` and can incur API charges. Three repeats make 24 model requests before any SDK retry. The graph and baseline see the same four frozen synthetic cases, use the same model, and produce the same eight structured fields. Each arm gets one model call per case. The graph gives its writer computed indicators and FinBERT sentiment. The baseline receives the same raw candles and headlines and must do the analysis in its one call. The benchmark records success rate, field accuracy, mean incorrect fields per parsed report, parse rate, and latency. Latency includes successful and failed attempts and may include the first FinBERT load.

This benchmark measures agreement with reference fields on synthetic cases. It cannot establish real-market prediction, investment returns, or a general hallucination reduction. Better results require a representative historical test set, time-aligned and licensed inputs, human-labeled news across varied events, and repeated paired runs.

## Reading and maintenance

- The study guide in `output/pdf/AutoAnalyst-Study-Guide.pdf` covers the code, formulas, walkthroughs, verification status, and interview practice.
- Use `uv lock --check` to check lockfile consistency. `uv audit --locked` checks the locked dependency set against advisories when the audit service is reachable.
- The signals are research labels and there is no order execution. Review [Yahoo Finance data use](https://ranaroussi.github.io/yfinance/index.html), [Finnhub API documentation](https://finnhub.io/docs/api/company-news), and the [FinBERT model license](https://huggingface.co/ProsusAI/finbert) before redistributing data or using the project commercially.
