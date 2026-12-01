from vidshare.ai import AiClient
from vidshare.config import Settings


class Resp:
    def __init__(self, status, data):
        self.status_code = status
        self._data = data

    def json(self):
        return self._data


class Session:
    def __init__(self, responses):
        self.responses = list(responses)
        self.urls = []

    def post(self, url, json, headers, timeout):
        self.urls.append(url)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


S = Settings(language_endpoint="https://lang/", language_key="k", vision_endpoint="https://vis",
             vision_key="k", safety_endpoint="https://safe", safety_key="k")


def test_sentiment_parsed():
    data = {"results": {"documents": [{"sentiment": "positive",
                                         "confidenceScores": {"positive": 0.912, "neutral": 0.05, "negative": 0.038}}]}}
    out = AiClient(S, Session([Resp(200, data)])).sentiment("great")
    assert out == {"label": "positive", "scores": {"positive": 0.91, "neutral": 0.05, "negative": 0.04}}


def test_moderation_flags_medium_severity():
    data = {"categoriesAnalysis": [{"category": "Hate", "severity": 4}, {"category": "Violence", "severity": 0}]}
    out = AiClient(S, Session([Resp(200, data)])).moderate("text")
    assert out["flagged"] is True and out["maxSeverity"] == 4


def test_moderation_allows_low_severity():
    data = {"categoriesAnalysis": [{"category": "Hate", "severity": 2}]}
    assert AiClient(S, Session([Resp(200, data)])).moderate("text")["flagged"] is False


def test_vision_falls_back_to_tags_only():
    tags = {"tagsResult": {"values": [{"name": "dog", "confidence": 0.95}, {"name": "blur", "confidence": 0.2}]}}
    session = Session([Resp(400, {}), Resp(200, tags)])
    out = AiClient(S, session).describe_image("https://img")
    assert out == {"tags": ["dog"], "caption": None}
    assert "features=tags,caption" in session.urls[0] and "features=tags&" in session.urls[1]


def test_failures_degrade_gracefully():
    import requests
    client = AiClient(S, Session([requests.Timeout("slow"), Resp(500, {})]))
    assert client.sentiment("x") is None
    assert client.moderate("x") is None


def test_disabled_when_not_configured():
    client = AiClient(Settings(), Session([]))
    assert client.sentiment("x") is None and client.moderate("x") is None and client.describe_image("u") is None
