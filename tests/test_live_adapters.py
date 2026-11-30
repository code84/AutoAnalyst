import json
from datetime import timedelta

import pytest

from autoanalyst.analysis import ResearchError
from autoanalyst.fixtures import AS_OF, fixture_analyst
from autoanalyst.llm import DEFAULT_MODEL, GEMINI_MODEL, GeminiAnalyst, OpenAIAnalyst
from autoanalyst.providers import company_news

httpx = pytest.importorskip("httpx")


def test_finnhub_filters_and_deduplicates_headlines(monkeypatch):
    def respond(request):
        assert request.url.host == "finnhub.io"
        assert request.headers["X-Finnhub-Token"] == "fixture-token"
        assert request.url.params["symbol"] == "BRK.B"
        timestamp = int(AS_OF.timestamp())
        old = int((AS_OF - timedelta(days=8)).timestamp())
        return httpx.Response(
            200,
            json=[
                {"datetime": timestamp + 1, "headline": "Future", "source": "Source"},
                {"datetime": timestamp - 1, "headline": "Report", "source": "Source"},
                {"datetime": timestamp - 2, "headline": "REPORT", "source": "Other"},
                {"datetime": old, "headline": "Old", "source": "Source"},
            ],
        )

    class Client(httpx.Client):
        def __init__(self, **options):
            super().__init__(transport=httpx.MockTransport(respond), **options)

    monkeypatch.setattr(httpx, "Client", Client)
    articles = company_news("BRK-B", AS_OF, "fixture-token")
    assert [(article.headline, article.source) for article in articles] == [
        ("Report", "Source")
    ]


def test_openai_sdk_parses_structured_output_and_fails_closed(monkeypatch):
    pytest.importorskip("openai")
    payload = {
        "symbol": "RISE",
        "aggregate_sentiment": "positive",
        "technical": {
            "close": 102.0,
            "rsi": 53.0459,
            "macd": 0.4150,
            "signal": 0.2617,
            "histogram": 0.1533,
        },
    }
    answer = fixture_analyst(payload)
    response_content = [
        {"type": "output_text", "text": answer.model_dump_json(), "annotations": []}
    ]

    def respond(request):
        body = json.loads(request.content)
        assert request.url.path == "/v1/responses"
        assert body["store"] is False
        assert body.get("tools", []) == []
        assert body["text"]["format"]["strict"] is True
        assert body["model"] == DEFAULT_MODEL
        assert json.loads(body["input"]) == payload
        return httpx.Response(
            200,
            json={
                "id": "resp_fixture",
                "object": "response",
                "created_at": 1,
                "status": "completed",
                "model": DEFAULT_MODEL,
                "parallel_tool_calls": False,
                "tool_choice": "none",
                "tools": [],
                "output": [
                    {
                        "id": "msg_fixture",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": response_content,
                    }
                ],
            },
        )

    class Client(httpx.Client):
        def __init__(self, **options):
            super().__init__(transport=httpx.MockTransport(respond), **options)

    monkeypatch.setattr(httpx, "Client", Client)
    analyst = OpenAIAnalyst("fixture-token", DEFAULT_MODEL)
    try:
        assert analyst(payload) == answer
        response_content[:] = [{"type": "refusal", "refusal": "Fixture refusal"}]
        with pytest.raises(ResearchError, match="no complete"):
            analyst(payload)
    finally:
        analyst.close()


def test_gemini_submits_schema_and_checks_response(monkeypatch):
    payload = {
        "symbol": "RISE",
        "aggregate_sentiment": "positive",
        "technical": {
            "close": 102.0,
            "rsi": 53.0459,
            "macd": 0.4150,
            "signal": 0.2617,
            "histogram": 0.1533,
        },
    }
    expected = fixture_analyst(payload)
    replies = iter(
        [
            (
                200,
                {
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {
                                "parts": [
                                    {"thought": True, "text": "not part of the report"},
                                    {"text": expected.model_dump_json()},
                                ]
                            },
                        }
                    ]
                },
            ),
            (200, {"candidates": [{"finishReason": "MAX_TOKENS"}]}),
            (429, {}),
        ]
    )

    def respond(request):
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.url.path.endswith(f"/{GEMINI_MODEL}:generateContent")
        assert request.headers["x-goog-api-key"] == "fixture-token"
        assert not request.url.query
        body = json.loads(request.content)
        assert "tools" not in body
        assert (
            body["generationConfig"]["responseJsonSchema"]["additionalProperties"]
            is False
        )
        assert json.loads(body["contents"][0]["parts"][0]["text"]) == payload
        status, data = next(replies)
        return httpx.Response(status, json=data)

    class Client(httpx.Client):
        def __init__(self, **options):
            super().__init__(transport=httpx.MockTransport(respond), **options)

    monkeypatch.setattr(httpx, "Client", Client)
    analyst = GeminiAnalyst("fixture-token")
    try:
        assert analyst(payload) == expected
        with pytest.raises(ResearchError, match="incomplete"):
            analyst(payload)
        with pytest.raises(ResearchError, match="quota"):
            analyst(payload)
    finally:
        analyst.close()
