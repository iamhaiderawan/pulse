import app as webapp


def fake_check(url):
    """Pretends to check a site: anything with 'down' in the address is down."""
    if "down" in url:
        return {"url": url, "up": False, "status": None, "ms": None}
    return {"url": url, "up": True, "status": 200, "ms": 42}


def test_health_says_ok():
    client = webapp.app.test_client()

    response = client.get("/health")

    assert response.status_code == 200
    assert response.text == "OK"


def test_api_status_lists_every_site(monkeypatch):
    monkeypatch.setenv("SITES", "https://good.example,https://down.example")
    monkeypatch.setattr(webapp, "check_site", fake_check)
    client = webapp.app.test_client()

    data = client.get("/api/status").get_json()

    assert len(data["results"]) == 2
    assert data["results"][0]["up"] is True
    assert data["results"][1]["up"] is False


def test_page_shows_up_and_down(monkeypatch):
    monkeypatch.setenv("SITES", "https://good.example,https://down.example")
    monkeypatch.setattr(webapp, "check_site", fake_check)
    client = webapp.app.test_client()

    page = client.get("/").text

    assert "UP" in page
    assert "DOWN" in page
    assert "https://down.example" in page


def test_build_info_comes_from_environment(monkeypatch):
    monkeypatch.setenv("APP_VERSION", "1.2.3")
    monkeypatch.setenv("GIT_COMMIT", "abc1234")
    monkeypatch.setattr(webapp, "check_site", fake_check)
    client = webapp.app.test_client()

    page = client.get("/").text

    assert "1.2.3" in page
    assert "abc1234" in page
