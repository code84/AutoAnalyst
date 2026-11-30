import json
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread

from autoanalyst import dashboard
from autoanalyst.fixtures import (
    candles_for,
    fixture_analyst,
    fixture_classifier,
    headlines_for,
)


def test_local_dashboard_keeps_credentials_server_side_and_preserves_chart_values(
    monkeypatch,
):
    class Analyst:
        def __init__(self, key):
            assert key == "test-report-key"

        def __call__(self, evidence):
            assert "headlines" not in evidence
            return fixture_analyst(evidence)

        def close(self):
            pass

    def news(symbol, now, key):
        assert key == "test-news-key"
        return headlines_for(symbol, now)

    monkeypatch.setenv("GEMINI_API_KEY", "test-report-key")
    monkeypatch.delenv("FINNHUB_API_KEY", raising=False)
    monkeypatch.setattr(dashboard, "GeminiAnalyst", Analyst)
    monkeypatch.setattr(dashboard, "company_news", news)
    monkeypatch.setattr(dashboard, "prices", candles_for)
    monkeypatch.setattr(dashboard, "finbert", fixture_classifier)

    with ThreadingHTTPServer(("127.0.0.1", 0), dashboard.DashboardHandler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_port
        origin = f"http://127.0.0.1:{port}"

        def send(method, path, body=None, headers=None):
            connection = HTTPConnection("127.0.0.1", port, timeout=8)
            try:
                connection.request(method, path, body, headers or {})
                response = connection.getresponse()
                return response.status, response.headers, response.read()
            finally:
                connection.close()

        try:
            assert json.loads(send("GET", "/api/status")[2]) == {"live": False}
            assert send("GET", "/.env")[0] == 404
            assert send("GET", "/", headers={"Host": "foreign.example"})[0] == 403
            page_status, headers, page = send("GET", "/")
            assert page_status == 200 and b"Research dashboard" in page
            assert "script-src 'self'" in headers["Content-Security-Policy"]
            assert send("GET", "/chart.js")[1]["Content-Type"].startswith(
                "text/javascript"
            )
            token_headers = {"Origin": origin, "Content-Type": "application/json"}
            assert (
                send("POST", "/api/research", '{"symbol":"RISE"}', token_headers)[0]
                == 503
            )
            monkeypatch.setenv("FINNHUB_API_KEY", "test-news-key")
            assert json.loads(send("GET", "/api/status")[2]) == {"live": True}
            foreign = {**token_headers, "Origin": "https://foreign.example"}
            assert send("POST", "/api/research", '{"symbol":"RISE"}', foreign)[0] == 403
            assert (
                send("POST", "/api/research", '{"symbol":"x/y"}', token_headers)[0]
                == 400
            )
            status, _, result = send(
                "POST", "/api/research", '{"symbol":"RISE"}', token_headers
            )
            assert status == 200
            assert b"test-report-key" not in result and b"test-news-key" not in result
            report = json.loads(result)
            assert report["claims"]["stance"] == "bullish"
            assert len(report["history"]) == report["candle_count"] == 60
            assert round(report["history"][-1]["rsi"], 4) == report["claims"]["rsi"]
        finally:
            server.shutdown()
