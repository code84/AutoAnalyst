import argparse
import json
import logging
import os
from datetime import UTC, datetime
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore

from autoanalyst.analysis import ResearchError, technicals
from autoanalyst.fixtures import (
    AS_OF,
    HEADLINES,
    candles_for,
    fixture_analyst,
    fixture_classifier,
    headlines_for,
)
from autoanalyst.llm import GeminiAnalyst
from autoanalyst.providers import company_news, finbert, prices
from autoanalyst.workflow import Request, State, report, research

STATIC = Path(__file__).resolve().parents[1] / "sites" / "autoanalyst" / "dist"
ASSETS = {
    "index.html": "text/html; charset=utf-8",
    "styles.css": "text/css; charset=utf-8",
    "app.js": "text/javascript; charset=utf-8",
    "chart.js": "text/javascript; charset=utf-8",
    "samples.js": "text/javascript; charset=utf-8",
    "favicon.svg": "image/svg+xml",
}
RESEARCH_SLOT = BoundedSemaphore()


def dashboard_report(state: State, *, demo: bool) -> dict:
    result = report(state, demo=demo).model_dump(mode="json")
    candles = state["candles"]
    result["history"] = []
    for index, candle in enumerate(candles, start=1):
        point = candle.model_dump(mode="json")
        if index >= 34:
            indicators = technicals(candles[:index])
            point.update(
                rsi=indicators.rsi,
                macd=indicators.macd,
                signal=indicators.signal,
                histogram=indicators.histogram,
            )
        result["history"].append(point)
    return result


def build_samples() -> None:
    samples = {}
    for symbol in HEADLINES:
        state = research(
            Request(symbol=symbol, as_of=AS_OF),
            candles_for,
            headlines_for,
            fixture_classifier,
            fixture_analyst,
        )
        samples[symbol] = dashboard_report(state, demo=True)
    payload = json.dumps(
        samples, ensure_ascii=True, separators=(",", ":"), allow_nan=False
    )
    (STATIC / "samples.js").write_text(
        f"globalThis.AUTOANALYST_SAMPLES = {payload};\n", encoding="utf-8"
    )


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "AutoAnalyst"
    sys_version = ""

    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def log_message(self, format, *args):
        pass

    def allowed_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in {f"localhost:{port}", f"127.0.0.1:{port}"}

    def send_data(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
            "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, body):
        self.send_data(
            status,
            json.dumps(body, ensure_ascii=True, allow_nan=False).encode(),
            "application/json",
        )

    def do_GET(self):
        if not self.allowed_host():
            self.send_json(403, {"error": "Use the local dashboard address."})
            return
        path = self.path.partition("?")[0]
        if path == "/api/status":
            enabled = all(
                os.environ.get(key, "").strip()
                for key in ("FINNHUB_API_KEY", "GEMINI_API_KEY")
            )
            self.send_json(200, {"live": enabled})
            return
        name = "index.html" if path == "/" else path.removeprefix("/")
        if name not in ASSETS:
            self.send_json(404, {"error": "Page unavailable."})
            return
        self.send_data(
            200,
            (STATIC / name).read_bytes(),
            ASSETS[name],
        )

    def do_POST(self):
        origin = self.headers.get("Origin")
        if (
            not self.allowed_host()
            or origin != f"http://{self.headers.get('Host')}"
            or self.headers.get("Sec-Fetch-Site") not in {None, "same-origin"}
        ):
            self.send_json(
                403, {"error": "Research requests must come from the local dashboard."}
            )
            return
        if self.path != "/api/research":
            self.send_json(404, {"error": "Page unavailable."})
            return
        if self.headers.get_content_type() != "application/json":
            self.send_json(415, {"error": "Expected JSON."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if (
                not 1 <= length <= 256
                or self.headers.get("Transfer-Encoding") is not None
            ):
                self.send_json(
                    413, {"error": "Request is too large or has an invalid length."}
                )
                return
            data = json.loads(self.rfile.read(length))
            if (
                not isinstance(data, dict)
                or set(data) != {"symbol"}
                or not isinstance(data["symbol"], str)
            ):
                raise ValueError
            request = Request(
                symbol=data["symbol"].strip().upper(), as_of=datetime.now(UTC)
            )
        except (ValueError, TypeError, TimeoutError):
            self.send_json(
                400, {"error": "Enter a US stock symbol such as AAPL or BRK.B."}
            )
            return

        news_key = os.environ.get("FINNHUB_API_KEY", "").strip()
        report_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not news_key or not report_key:
            self.send_json(
                503,
                {
                    "error": "Add FINNHUB_API_KEY and GEMINI_API_KEY to the server environment."
                },
            )
            return
        if not RESEARCH_SLOT.acquire(blocking=False):
            self.send_json(
                429,
                {"error": "A research request is already running. Try again shortly."},
            )
            return
        try:
            analyst = GeminiAnalyst(report_key)
            try:
                state = research(
                    request,
                    prices,
                    partial(company_news, key=news_key),
                    finbert,
                    analyst,
                )
                result = dashboard_report(state, demo=False)
            finally:
                analyst.close()
        except ResearchError as exc:
            self.send_json(502, {"error": str(exc)})
        except ModuleNotFoundError:
            self.send_json(
                503,
                {"error": "Install the live dependency set in the server environment."},
            )
        except (OSError, RuntimeError, ValueError):
            self.send_json(
                500,
                {
                    "error": "Research could not finish. The sample reports are still available."
                },
            )
        else:
            self.send_json(200, result)
        finally:
            RESEARCH_SLOT.release()


def main():
    parser = argparse.ArgumentParser(description="AutoAnalyst research dashboard")
    parser.add_argument("--build-samples", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.build_samples:
        build_samples()
        return
    for logger in ("httpx", "httpcore", "yfinance"):
        logging.getLogger(logger).setLevel(logging.CRITICAL)
    with ThreadingHTTPServer(("127.0.0.1", args.port), DashboardHandler) as server:
        print(
            f"AutoAnalyst dashboard: http://127.0.0.1:{server.server_port}", flush=True
        )
        server.serve_forever()


if __name__ == "__main__":
    main()
