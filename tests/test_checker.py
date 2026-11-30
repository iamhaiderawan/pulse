import requests

import checker


class FakeResponse:
    """Pretends to be a website's answer, with the status code we choose."""

    def __init__(self, status_code):
        self.status_code = status_code


def test_site_that_answers_200_is_up(monkeypatch):
    monkeypatch.setattr(checker.requests, "get", lambda url, timeout: FakeResponse(200))

    result = checker.check_site("https://example.com")

    assert result["up"] is True
    assert result["status"] == 200


def test_site_that_answers_500_is_down(monkeypatch):
    monkeypatch.setattr(checker.requests, "get", lambda url, timeout: FakeResponse(500))

    result = checker.check_site("https://example.com")

    assert result["up"] is False
    assert result["status"] == 500


def test_site_that_does_not_answer_is_down(monkeypatch):
    def no_answer(url, timeout):
        raise requests.Timeout()

    monkeypatch.setattr(checker.requests, "get", no_answer)

    result = checker.check_site("https://example.com")

    assert result["up"] is False
    assert result["status"] is None