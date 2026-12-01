import time

import app as webapp


def fake_check(url):
    """Pretends to check a site: anything with 'down' in the address is down, 'slow' takes 900 ms."""
    if "down" in url:
        return {"url": url, "up": False, "status": None, "ms": None}
    if "slow" in url:
        return {"url": url, "up": True, "status": 200, "ms": 900}
    return {"url": url, "up": True, "status": 200, "ms": 42}


def test_health_says_ok():
    client = webapp.app.test_client()

    response = client.get("/health")

    assert response.status_code == 200
    assert response.text == "OK"


def test_sites_are_read_as_name_and_address():
    sites = webapp.parse_sites("PeerEd dev|https://dev.example, Staging|https://staging.example")

    assert sites == [("PeerEd dev", "https://dev.example"), ("Staging", "https://staging.example")]


def test_a_site_without_a_name_uses_its_address_as_name():
    assert webapp.parse_sites("https://example.com") == [("https://example.com", "https://example.com")]


def test_api_status_lists_every_site_by_name(monkeypatch):
    monkeypatch.setenv("SITES", "Good|https://good.example,Broken|https://down.example")
    monkeypatch.setattr(webapp, "check_site", fake_check)
    client = webapp.app.test_client()

    data = client.get("/api/status").get_json()

    assert [r["name"] for r in data["results"]] == ["Good", "Broken"]
    assert data["results"][0]["up"] is True
    assert data["results"][1]["up"] is False


def test_addresses_are_never_shown(monkeypatch):
    monkeypatch.setenv("SITES", "PeerEd dev|https://secret-dev.example")
    monkeypatch.setattr(webapp, "check_site", fake_check)
    client = webapp.app.test_client()

    page = client.get("/").text
    api = client.get("/api/status").text

    assert "PeerEd dev" in page
    assert "secret-dev.example" not in page
    assert "secret-dev.example" not in api


def test_summary_says_all_operational_when_everything_is_up():
    results = [{"up": True}, {"up": True}]

    assert webapp.summary(results) == {"ok": True, "text": "All systems operational"}


def test_summary_counts_sites_that_are_down():
    results = [{"up": True}, {"up": False}, {"up": False}]

    assert webapp.summary(results) == {"ok": False, "text": "2 of 3 down"}


def test_speed_labels():
    assert webapp.speed({"up": True, "ms": 120}) == "fast"
    assert webapp.speed({"up": True, "ms": 900}) == "slow"
    assert webapp.speed({"up": True, "ms": 2000}) == "very-slow"
    assert webapp.speed({"up": False, "ms": None}) == "down"


def test_sites_are_checked_at_the_same_time(monkeypatch):
    def slow_check(url):
        time.sleep(0.3)
        return {"url": url, "up": True, "status": 200, "ms": 300}

    monkeypatch.setenv("SITES", ",".join(f"S{i}|https://s{i}.example" for i in range(5)))
    monkeypatch.setattr(webapp, "check_site", slow_check)

    start = time.time()
    results = webapp.check_all()
    took = time.time() - start

    assert len(results) == 5
    assert took < 1.0   # one after another would take 1.5 s


def test_build_time_is_shown_in_pakistan_time():
    assert webapp.format_build_time("2026-11-30T10:19:00Z") == "30 Nov 2026 15:19 PKT"


def test_unknown_build_time_is_shown_as_it_is():
    assert webapp.format_build_time("unknown") == "unknown"


def test_build_info_comes_from_environment(monkeypatch):
    monkeypatch.setenv("APP_VERSION", "1.2.3")
    monkeypatch.setenv("GIT_COMMIT", "abc1234")
    monkeypatch.setenv("BUILD_TIME", "2026-11-30T10:19:00Z")
    monkeypatch.setattr(webapp, "check_site", fake_check)
    client = webapp.app.test_client()

    page = client.get("/").text

    assert "1.2.3" in page
    assert "abc1234" in page
    assert "15:19 PKT" in page



def test_work_waits_and_answers(monkeypatch):
    waited = []
    monkeypatch.setattr(webapp.time, "sleep", lambda seconds: waited.append(seconds))

    data = webapp.app.test_client().get("/work?ms=300").get_json()

    assert data == {"worked_ms": 300}
    assert waited == [0.3]


def test_work_never_waits_more_than_two_seconds(monkeypatch):
    monkeypatch.setattr(webapp.time, "sleep", lambda seconds: None)

    data = webapp.app.test_client().get("/work?ms=99999").get_json()

    assert data == {"worked_ms": 2000}